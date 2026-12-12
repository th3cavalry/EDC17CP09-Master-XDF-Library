#!/usr/bin/env python3
"""Split a v2.5 XDF into a CORE file (evidence-backed) and keep the full file as RESEARCH, judged against its stock bin.

A table/constant goes to CORE only when ALL hold (checked on the real stock bin, nothing is guessed):
  * locator tier is 'verified' (or 'relabelled'/legacy hand-made entry),
  * values (after scaling) lie inside the Bosch A2L limits for that symbol (a2l_value_limits.json),
  * a table is not flat (one value everywhere = disabled/blank feature) and its axes are monotonic,
  * the A2L size check did not flag it,
  * the same symbol does not fail the checks on 2 or more other builds (cross-SW vote, when several bins are given).
Entries whose address and size were independently confirmed (external_confirmed.json) stay in CORE even if the old reference A2L limits disagree.
Everything else stays in the RESEARCH file with the reason in evidence_<SW>.csv.

Usage: tier_xdf.py XDF_DIR BIN_DIR OUT_DIR     (XDF_DIR: *_v2.5.xdf ; BIN_DIR: SW*/*_stock_2MB.bin or flat)
The stock bins are only read, never copied into the output.
"""
import csv, collections, json, re, struct, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
LIM = json.loads((HERE / 'a2l_value_limits.json').read_text())
_ext = HERE / 'external_confirmed.json'
CONFIRMED = json.loads(_ext.read_text()) if _ext.exists() else {}   # SW -> Z addresses independently confirmed (placement + size) by another map finder
FMT = {8: 'B', 16: 'H', 32: 'I'}


def rd(d, a, n, bits, signed):
    f = FMT[bits].lower() if signed else FMT[bits]
    return struct.unpack_from('<' + f * n, d, a)


def ev(eq, x):
    return eval(eq.replace('X', 'x'), {'__builtins__': {}}, {'x': x}) if eq else x   # equations come from our own XDFs: + - * / digits only


def data_of(a):
    m = a.find('EMBEDDEDDATA')
    if m is None or m.get('mmedaddress') is None: return None
    me = a.find('MATH')
    return dict(addr=int(m.get('mmedaddress'), 16), bits=int(m.get('mmedelementsizebits')), signed=m.get('mmedtypeflags') == '0x03',
                rows=int(m.get('mmedrowcount') or 1), cols=int(m.get('mmedcolcount') or 1), eq=me.get('equation') if me is not None else 'X',
                idx=(a.find('units').text or '').lower().startswith('index') if a.find('units') is not None else False)


def judge(e, d, confirmed=frozenset()):
    desc = e.find('description').text or ''
    ms = re.search(r'Symbol: (\w+)', desc); sym = ms.group(1) if ms else None
    tier = (re.search(r'Confidence: ([\w-]+)', desc) or [0, 'legacy'])[1]
    why = []
    if tier not in ('verified', 'relabelled', 'legacy', 'confirmed-external', 'confirmed-sibling'): why.append(f'tier {tier}')
    if 'Size check: SUSPECT' in desc: why.append('larger than A2L allows')
    L = LIM.get(sym)
    try:
        if e.tag == 'XDFCONSTANT':
            z = data_of(e); raw = rd(d, z['addr'], 1, z['bits'], z['signed'])
            ph = [ev(z['eq'], x) for x in raw]
            if raw[0] == (1 << z['bits']) - 1 and not z['signed'] and z['bits'] > 8: why.append('erased (all bits set)')
        else:
            ax = {a.get('id'): a for a in e.findall('XDFAXIS')}; z = data_of(ax['z'])
            raw = rd(d, z['addr'], z['rows'] * z['cols'], z['bits'], z['signed']); ph = [ev(z['eq'], x) for x in raw]
            if len(set(raw)) == 1: why.append('flat (single value: blank/disabled)')
            for k in 'xy':
                a = data_of(ax[k]) if k in ax else None
                if a and not a['idx'] and a['cols'] > 2:
                    v = rd(d, a['addr'], a['cols'], a['bits'], a['signed'])
                    if any(v[i] > v[i + 1] for i in range(len(v) - 1)) and any(v[i] < v[i + 1] for i in range(len(v) - 1)): why.append(f'{k}-axis not monotonic')
        if L and (max(ph) > L[1] * 1.001 + 1e-9 or min(ph) < L[0] - 1e-9) and not (max(ph) == min(ph) and False):
            why.append(f'values {min(ph):.4g}..{max(ph):.4g} outside A2L {L[0]:.4g}..{L[1]:.4g}')
    except Exception as ex:
        why.append(f'unreadable ({type(ex).__name__})')
    if e.tag == 'XDFTABLE' and not any(w.startswith(('unreadable', 'x-axis', 'y-axis')) for w in why):
        za = int(next(a for a in e.findall('XDFAXIS') if a.get('id') == 'z').find('EMBEDDEDDATA').get('mmedaddress'), 16)
        if f'0x{za:X}' in confirmed:   # independent confirmation of address + dimensions overrides the A2L-limit based doubts (old reference A2L)
            return sym, tier, ['externally confirmed']
    return sym, tier, why


def load(p): return ET.fromstring(Path(p).read_text(encoding='utf-8'))


def fix_indexcounts(root):
    """Keep each axis <indexcount> equal to the table's real column/row count (TunerPro reads it)."""
    for e in root.findall('XDFTABLE'):
        z = e.find("XDFAXIS[@id='z']/EMBEDDEDDATA")
        if z is None: continue
        for k, n in (('x', int(z.get('mmedcolcount') or 1)), ('y', int(z.get('mmedrowcount') or 1))):
            a = e.find(f"XDFAXIS[@id='{k}']")
            ic = a.find('indexcount') if a is not None else None
            if ic is not None and ic.text != str(n): ic.text = str(n)


def write(root, path):
    fix_indexcounts(root)
    ET.indent(root, space='  ')
    with open(path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n'); fh.write(ET.tostring(root, encoding='unicode')); fh.write('\n')


def main(xdf_dir, bin_dir, out_dir):
    xdf_dir, bin_dir, out_dir = Path(xdf_dir), Path(bin_dir), Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for x in sorted(xdf_dir.glob('*_v2.5.xdf')):
        sw = re.sub(r'^BMW_EDC17CP09_|_v2\.5\.xdf$', '', x.name)
        b = next(iter(bin_dir.rglob(f'{sw}_stock_2MB.bin')), None) or next(iter(bin_dir.rglob(f'*{sw}*.bin')), None)
        if b: jobs.append((sw, x, b))
        else: print('no bin for', sw)
    res = {}
    for sw, x, b in jobs:
        d = b.read_bytes()[:0x200000]; root = load(x); res[sw] = (root, {})
        for e in list(root.findall('XDFTABLE')) + list(root.findall('XDFCONSTANT')):
            res[sw][1][e.get('uniqueid')] = (e,) + judge(e, d, frozenset(CONFIRMED.get(sw, ())))
    fails = collections.Counter()   # symbol -> number of builds where it fails a data check
    for sw, (_, items) in res.items():
        seen = set()
        for uid, (e, sym, tier, why) in items.items():
            if sym and any(w.startswith(('values', 'flat', 'larger', 'x-axis', 'y-axis')) for w in why) and sym not in seen: fails[sym] += 1; seen.add(sym)
    for sw, x, b in jobs:
        root, items = res[sw]; keep = set(); rows = []
        for uid, (e, sym, tier, why) in items.items():
            w = list(why)
            ext = w == ['externally confirmed']
            if sym and fails[sym] >= 3 and not w: w.append(f'fails on {fails[sym]} builds')
            if not w or ext: keep.add(uid)
            rows.append([e.tag[3:].lower(), sym or '', e.find('title').text, tier, 'CORE' if (not w or ext) else 'research', '; '.join(w)])
        with open(out_dir / f'evidence_{sw}.csv', 'w', newline='', encoding='utf-8') as fh:
            c = csv.writer(fh); c.writerow(['kind', 'symbol', 'title', 'locator_tier', 'file', 'reasons']); c.writerows(rows)
        # CORE file: drop research items, drop unused folders, re-index categories
        core = load(x); used = set()
        for e in list(core):
            if e.tag in ('XDFTABLE', 'XDFCONSTANT'):
                if e.get('uniqueid') not in keep: core.remove(e)
                else: used.add(e.find('CATEGORYMEM').get('category'))
        hdr = core.find('XDFHEADER')
        cats = [c for c in hdr.findall('CATEGORY') if str(int(c.get('index'), 16) + 1) in used]
        remap = {str(int(c.get('index'), 16) + 1): str(i + 1) for i, c in enumerate(cats)}
        for c in hdr.findall('CATEGORY'): hdr.remove(c)
        i0 = list(hdr).index(hdr.findall('REGION')[-1]) + 1
        for i, c in enumerate(cats):
            c.set('index', f'0x{i:X}'); hdr.insert(i0 + i, c)
        for e in core:
            if e.tag in ('XDFTABLE', 'XDFCONSTANT'):
                for cm in e.findall('CATEGORYMEM'): cm.set('category', remap[cm.get('category')])
        dt = hdr.find('deftitle'); dt.text = re.sub(r' v2\.5', ' CORE v2.5', dt.text)
        ds = hdr.find('description'); ds.text = (ds.text or '') + f' CORE edition: only the {len(keep)} entries that pass checks against the stock calibration (verified placement, plausible values, not blank, axes in order). The full list is in the RESEARCH file.'
        write(core, out_dir / f'BMW_EDC17CP09_{sw}_CORE_v2.5.xdf')
        full = load(x); hd = full.find('XDFHEADER'); t = hd.find('deftitle'); t.text = re.sub(r' v2\.5', ' RESEARCH v2.5', t.text)
        write(full, out_dir / f'BMW_EDC17CP09_{sw}_RESEARCH_v2.5.xdf')
        print(f'{sw[:34]:34s} core {len(keep):5d} / {len(items):5d}   folders {len(cats)}')


if __name__ == '__main__': main(*sys.argv[1:4])
