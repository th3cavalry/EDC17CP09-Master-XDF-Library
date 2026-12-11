"""Refresh a per-SW README (summary, changelog, full table/constant indexes) from its XDF, keeping the hand-written parts."""
from __future__ import annotations
import re
import xml.etree.ElementTree as ET

TIER_RE = re.compile(r'\[edc17_locator: (verified|bracketed|gap-aligned|sibling-matched)\b[^\]]*\]')


def _clean(desc):
    d = TIER_RE.sub(lambda m: f'[{m.group(1)}]', desc or '')
    return re.sub(r'\s+', ' ', d).replace('|', '/').strip()


def refresh(readme_path, xdf_path, version, changelog, modules=None, code_loads=None, validator=None, date='2026-12-10'):
    text = open(readme_path, encoding='utf-8').read()
    root = ET.parse(xdf_path).getroot(); hdr = root.find('XDFHEADER')
    cats = {str(int(c.get('index'), 16) + 1): c.get('name') for c in hdr.findall('CATEGORY')}
    tabs, cons = [], []
    tiers = {'verified': 0, 'bracketed': 0, 'gap-aligned': 0, 'sibling-matched': 0}
    legacy_t = legacy_c = 0
    for el in root.iter('XDFTABLE'):
        t = el.findtext('title') or ''; ds = el.findtext('description') or ''
        m = TIER_RE.search(ds)
        if m: tiers[m.group(1)] += 1
        elif 'Bosch A2L' not in ds and not re.search(r'\[[A-Za-z][A-Za-z0-9_\.]*\]', t): legacy_t += 1
        ax = {a.get('id'): a.find('EMBEDDEDDATA') for a in el.findall('XDFAXIS')}
        z = ax.get('z'); za = int(z.get('mmedaddress'), 16)
        loc = f'`0x{za:X}`'
        for k in ('x', 'y'):
            e = ax.get(k)
            if e is not None and e.get('mmedaddress'): loc += f' {k.upper()}:`0x{int(e.get("mmedaddress"), 16):X}`'
        size = f"{z.get('mmedcolcount') or 1}x{z.get('mmedrowcount') or 1}"
        tabs.append((za, f"| {t.replace('|', '/')} | {cats.get(el.find('CATEGORYMEM').get('category'), '')} | {loc} | {size} | {_clean(ds)} |"))
    for el in root.iter('XDFCONSTANT'):
        t = el.findtext('title') or ''; ds = el.findtext('description') or ''
        m = TIER_RE.search(ds)
        if m: tiers[m.group(1)] += 1
        elif 'Bosch A2L' not in ds and not re.search(r'\[[A-Za-z][A-Za-z0-9_\.]*\]', t): legacy_c += 1
        e = el.find('EMBEDDEDDATA'); a = int(e.get('mmedaddress'), 16)
        cons.append((a, f"| {t.replace('|', '/')} | `0x{a:X}` | {e.get('mmedelementsizebits')}-bit | {_clean(ds)} |"))
    tabs.sort(); cons.sort()
    nT, nC = len(tabs), len(cons)
    # header / version mentions
    text = re.sub(r'\(`v\d+\.\d+`\)', f'(`v{version}`)', text, count=2)
    text = re.sub(r'_v\d+\.\d+\.xdf', f'_v{version}.xdf', text)
    # summary block
    summ = (f"## Definition Summary (`v{version}`)\n\n"
            f"- **Tables (Maps, Curves, Arrays, Shared Axes, Legacy):** {nT}\n"
            f"- **Scalar Constants:** {nC}\n"
            f"- **Total Definitions:** {nT + nC}\n"
            f"- **Bosch A2L Placement Breakdown:** `{tiers['verified']}` verified, `{tiers['bracketed']}` bracketed, "
            f"`{tiers['gap-aligned']}` gap-aligned, `{tiers['sibling-matched']}` sibling-matched"
            + (f" (TriCore A9 modules: `{modules}`, traced code loads: `{code_loads}`)" if modules else '') + "\n"
            f"- **Non-overlapping Non-A2L Legacy / DFES Tables Preserved:** {legacy_t} tables, {legacy_c} constants\n"
            + (f"- **Validator Status (`tools/validate_xdf.py`):** **{validator}**\n" if validator else '') + "\n")
    text = re.sub(r'## Definition Summary.*?(?=## Changelog)', summ, text, flags=re.S)
    text = text.replace('## Changelog\n\n', f'## Changelog\n\n- **v{version} ({date}):** {changelog}\n', 1)
    th = '| Table Name | Category | Location (Z / Axes) | Size | Description |\n| :--- | :--- | :--- | :--- | :--- |\n'
    m = re.search(r'## Complete Scalar Constants List[^\n]*\n\n(\|[^\n]*\n\|[^\n]*\n)', text)
    ch = m.group(1) if m else '| Constant Name | Location | Size | Description |\n| :--- | :--- | :--- | :--- |\n'
    head = text[:text.index('## Complete Table List')]
    text = (head + f'## Complete Table List ({nT} Tables)\n\n' + th + '\n'.join(r for _, r in tabs) + '\n\n'
            + f'## Complete Scalar Constants List ({nC} Constants)\n\n' + ch + '\n'.join(r for _, r in cons) + '\n')
    open(readme_path, 'w', encoding='utf-8').write(text)
    return nT, nC, tiers
