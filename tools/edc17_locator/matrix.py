"""Cross-SW workbook: what each SW is missing, why, and reverse-engineering targets for parameters no SW has."""
from __future__ import annotations
import collections
from locator import TIERS


def status_of(n, res, in_xdf, loc):
    if n in in_xdf: return 'XDF', in_xdf[n]
    r = res.get(n)
    if r and r['tier'] in TIERS:
        d = loc.by[n]
        if 'FLOAT32_IEEE' in (d['z_dt'], d['x_dt']): return 'float', f"0x{r['addr']:X}"
        return 'placed-not-exported', f"0x{r['addr']:X}"
    if r and r['tier'] in ('one-sided', 'gap-candidate', 'sibling-candidate'): return 'candidate', f"0x{r['addr']:X}"
    if r and r['tier'] == 'overlap-dropped': return 'overlap', ''
    if r and r['tier'] == 'reject': return 'negative', ''
    return 'no-evidence', ''


def window(n, loc, res):
    """Address window between the nearest placed neighbours of n in its reference struct."""
    d = loc.by[n]; ch = loc.chains.get(d['mod'], [])
    i = next((k for k, x in enumerate(ch) if x['name'] == n), None)
    if i is None: return ''
    prv = next((res[x['name']] for x in reversed(ch[:i]) if x['name'] in res and res[x['name']]['tier'] in TIERS), None)
    nxt = next((res[x['name']] for x in ch[i + 1:] if x['name'] in res and res[x['name']]['tier'] in TIERS), None)
    lo = prv['addr'] + max(1, prv['len']) if prv else None
    hi = nxt['addr'] if nxt else None
    if lo is None and hi is None: return ''
    return f"{'?' if lo is None else f'0x{lo:X}'}-{'?' if hi is None else f'0x{hi:X}'}"


def p574_sites(loc, d, limit=4):
    """Reference-image code addresses whose [a9]-relative loads touch this parameter."""
    ref = loc.R; out = []
    if d['mod'] < 0: return ''
    for p, a9o, seq in loc.PS:
        if a9o != 4 * d['mod']: continue
        for fo, mn in seq:
            if d['rel'] <= fo < d['rel'] + max(1, d['len']):
                out.append(f'0x{0x80000000 + p:X} {mn} +{fo - d["rel"]}' if fo != d['rel'] else f'0x{0x80000000 + p:X} {mn}')
                break
        if len(out) >= limit: break
    return '; '.join(out)


def build(runs, out_path, tr=None):
    """runs: {sw: dict(loc=..., res=..., in_xdf={sym: data_addr_hex})} (res includes stage-2 placements)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    tr = tr or {}; sws = sorted(runs); any_loc = runs[sws[0]]['loc']
    names = [d['name'] for d in any_loc.E]
    ST = {sw: {n: status_of(n, runs[sw]['res'], runs[sw]['in_xdf'], runs[sw]['loc']) for n in names} for sw in sws}
    H = Font(name='Arial', bold=True, color='FFFFFF'); HF = PatternFill('solid', start_color='1F3864'); BF = Font(name='Arial', size=10)
    wb = Workbook(); s0 = wb.active; s0.title = 'Summary'
    s0['A1'] = 'Bosch A2L parameters vs XDFs, per software version'; s0['A1'].font = Font(name='Arial', bold=True, size=14)
    cats = ['XDF', 'float', 'placed-not-exported', 'candidate', 'overlap', 'negative', 'no-evidence']
    lab = {'XDF': 'In XDF', 'float': 'Located, float32 (not exported)', 'placed-not-exported': 'Located, not exported (overlap with base entry)',
           'candidate': 'Lower-confidence candidate only', 'overlap': 'Lost a byte-overlap contest', 'negative': 'Evidence negative everywhere',
           'no-evidence': 'No evidence in this build'}
    s0.append([]); s0.append(['Status'] + sws)
    for c in s0[3]: c.font = H; c.fill = HF
    for c in cats:
        s0.append([lab[c]] + [sum(1 for n in names if ST[sw][n][0] == c) for sw in sws])
    s0.append(['In scope (excl. per-DTC arrays, ASCII)'] + [len(names)] * len(sws))
    s0.append([]); s0.append(['In every XDF', sum(1 for n in names if all(ST[sw][n][0] == 'XDF' for sw in sws))])
    s0.append(['In no XDF', sum(1 for n in names if all(ST[sw][n][0] != 'XDF' for sw in sws))])
    for row in s0.iter_rows(min_row=4):
        for c in row: c.font = BF
    s0.column_dimensions['A'].width = 46
    for i in range(len(sws)): s0.column_dimensions[get_column_letter(i + 2)].width = 12
    notes = ['Codes on the "Missing by SW" sheet: XDF = in that SW\'s XDF; candidate@addr = lower-confidence position; '
             'overlap / negative / no-evidence = not located (see Summary labels); float@addr = located but not exported.',
             '"RE targets" lists parameters in no XDF with the reference (P574) code sites that load them and, per SW, the address window '
             'between the nearest placed neighbours in the same Bosch struct.']
    for i, t in enumerate(notes): s0.cell(row=s0.max_row + 2 + i, column=1, value=t).font = BF
    # Missing by SW
    ws = wb.create_sheet('Missing by SW')
    hdr = ['Bosch symbol', 'English name', 'Type', 'Function', 'In # XDFs'] + sws + ['A2L description']
    ws.append(hdr)
    rows = []
    for n in names:
        k = sum(1 for sw in sws if ST[sw][n][0] == 'XDF')
        if k == len(sws): continue
        d = any_loc.by[n]
        cells = []
        for sw in sws:
            c, a = ST[sw][n]
            cells.append('XDF' if c == 'XDF' else (f'{c}@{a}' if a else c))
        rows.append([n, tr.get(n, {}).get('title', ''), d['kind'], d.get('fn') or '', k] + cells + [d['desc']])
    rows.sort(key=lambda r: (r[4], r[2] not in ('MAP', 'CURVE'), r[3], r[0]))
    for r in rows: ws.append(r)
    # RE targets
    wr = wb.create_sheet('RE targets')
    wr.append(['Bosch symbol', 'English name', 'Type', 'Function', 'Reference module #', 'Offset in module', 'Bytes',
               'P574 code sites (address, load)'] + [f'{sw} window' for sw in sws] + ['A2L description'])
    for n in names:
        if any(ST[sw][n][0] == 'XDF' for sw in sws): continue
        d = any_loc.by[n]
        wr.append([n, tr.get(n, {}).get('title', ''), d['kind'], d.get('fn') or '', d['mod'], d['rel'], d['len'], p574_sites(any_loc, d)]
                  + [window(n, runs[sw]['loc'], runs[sw]['res']) for sw in sws] + [d['desc']])
    for sheet, widths in ((ws, [34, 34, 9, 22, 9] + [22] * len(sws) + [60]), (wr, [34, 34, 9, 22, 10, 10, 7, 46] + [22] * len(sws) + [60])):
        for c in sheet[1]: c.font = H; c.fill = HF; c.alignment = Alignment(wrap_text=True, vertical='center')
        for row in sheet.iter_rows(min_row=2):
            for c in row:
                c.font = BF
                if isinstance(c.value, str) and c.value.startswith('='): c.data_type = 's'
        sheet.freeze_panes = 'B2'; sheet.auto_filter.ref = sheet.dimensions
        for i, w in enumerate(widths, 1): sheet.column_dimensions[get_column_letter(i)].width = w
    wb.save(out_path)
    return {sw: collections.Counter(v[0] for v in ST[sw].values()) for sw in sws}
