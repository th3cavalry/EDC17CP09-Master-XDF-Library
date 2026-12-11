"""Findings workbook (.xlsx via openpyxl) with CSV fallback."""
from __future__ import annotations
import csv, bisect, collections, struct
from pathlib import Path
from a2l import SZ, rd
from locator import TIERS
from xdf_out import data_addr


def _cm(ref, n):
    return ref.cms.get(n, {'unit': '', 'eq': 'X', 'scale': 1.0, 'offset': 0.0})


def _val(loc, d, buf, a):
    ref = loc.R; k = d['kind']; cm = _cm(ref, d['cm'])
    def ph(v): return [round(x * cm['scale'] + cm['offset'], 4) for x in v]
    try:
        if (k in ('MAP', 'CURVE') and not d['shared']) or k == 'AXIS_PTS':
            L = loc.lay(buf, a, d); part = L['z'] if k != 'AXIS_PTS' else L['x']
            dims = (f"{L['nx']}x{L['ny']}" if k == 'MAP' else str(L['nx'])) if k != 'AXIS_PTS' else str(L['x'][2])
            axs = f"X 0x{L['x'][0]:X}" + (f", Y 0x{L['y'][0]:X}" if 'y' in L else '') if k != 'AXIS_PTS' else ''
            v = rd(buf, *part); dt = part[1]
        else:
            dt = d['z_dt'] or 'UWORD'; cnt = max(1, d['len'] // SZ[dt]); v = rd(buf, a, dt, cnt)
            dims = '1' if k == 'VALUE' else (f"{d['nx']}x{d['ny']}" if k == 'MAP' else str(cnt)); axs = ''
        p = v if dt == 'FLOAT32_IEEE' else ph(v)
        p = [round(x, 4) for x in p]
        return dims, axs, (p[0] if len(p) == 1 else f'{min(p)} … {max(p)} ({len(p)} values)'), dt
    except Exception:
        return '', '', '', d['z_dt']


def build(loc, res, notes, out_path, tr=None, sw='?', epk='?', anchors=None, xlsx=True):
    ref = loc.R; tr = tr or {}; b = loc.b
    COLS = ['Bosch symbol', 'English name', 'Type', 'Dims', 'Record address', 'Data address', 'Axis addresses', 'Data type', 'Unit',
            'Conversion', 'Value in target (phys)', 'Reference value (phys)', 'Confidence', 'Identical copy nearby', 'XDF status',
            'Function', 'A2L description', 'English description']
    W = [34, 40, 9, 8, 13, 13, 22, 13, 10, 18, 26, 26, 13, 12, 34, 22, 50, 50]
    def row(n, r, status):
        d = loc.by[n]; dims, axs, val, dt = _val(loc, d, b, r['addr']); _, _, pval, _ = _val(loc, d, ref.bin, d['off'])
        cm = _cm(ref, d['cm'])
        return [n, tr.get(n, {}).get('title', ''), d['kind'], dims, f"0x{r['addr']:X}", f"0x{data_addr(loc, d, r['addr']):X}", axs, dt,
                cm['unit'], cm['eq'], val, pval, r['tier'], 'yes' if r.get('ambiguous_copy') else '', status, d.get('fn') or '',
                d['desc'], tr.get(n, {}).get('desc', '')]
    st = notes.get('status', {})
    located = [row(n, r, st.get(n, '')) for n, r in sorted(res.items(), key=lambda kv: kv[1]['addr']) if r['tier'] in TIERS]
    cand = [row(n, r, '') for n, r in sorted(res.items(), key=lambda kv: kv[1]['addr']) if r['tier'] in ('one-sided', 'gap-candidate', 'sibling-candidate')]
    conf = [[n, loc.by[n]['kind'], r['tier'], f"0x{data_addr(loc, loc.by[n], r['addr']):X}", st.get(n, '')]
            for n, r in res.items() if r['tier'] in TIERS and (st.get(n, '').startswith('CONFLICT') or (st.get(n, '').startswith('not added: overlaps') and f'[{n}]' not in st.get(n, '')))]
    named = [[t, f'0x{za:X}', n, tr.get(n, {}).get('title', ''), tier, loc.by[n]['desc']] for t, za, n, tier in notes.get('named', [])]
    claimed = bytearray(0x200000)
    for n, r in res.items():
        if r['tier'] in TIERS: claimed[r['addr']:r['addr'] + max(1, r['len'])] = b'\x01' * max(1, r['len'])
    for za, nb in notes.get('xdf_spans', []): claimed[za:za + nb] = b'\x01' * nb
    pfn = collections.defaultdict(collections.Counter)
    for n, r in res.items():
        if r['tier'] in TIERS:
            k = bisect.bisect_right(loc.pp, r['addr']) - 1
            if k >= 0 and loc.by[n].get('fn'): pfn[k][loc.by[n]['fn']] += 1
    cand_at = {r['addr']: n for n, r in res.items() if r['tier'] in ('one-sided', 'gap-candidate', 'sibling-candidate')}
    unk = []
    for kind, nx, ny, a, e, xs, ys in loc.unidentified(claimed):
        k = bisect.bisect_right(loc.pp, a) - 1
        zs = struct.unpack_from(f'<{nx * ny}h', b, a + (4 + 2 * (nx + ny) if kind == 'MAP' else 2 + 2 * nx))
        unk.append([f'0x{a:X}', kind, f'{nx}x{ny}' if kind == 'MAP' else str(nx), ', '.join(map(str, xs)), ', '.join(map(str, ys)) if ys else '',
                    f'{min(zs)} … {max(zs)}', k, ', '.join(f for f, _ in pfn[k].most_common(2)), cand_at.get(a, '')])
    anchors = anchors or {}
    nl = [[d['name'], tr.get(d['name'], {}).get('title', ''), d['kind'], d.get('fn') or '', f"0x{d['off'] + 0x80000000:X}",
           {'overlap-dropped': 'placement collided with a stronger one', 'reject': 'evidence negative at every candidate position'}.get(res.get(d['name'], {}).get('tier'),
            'no seed or usable evidence (struct changed or parameter removed)'), d['desc']]
          for d in loc.E if d['name'] not in res or res[d['name']]['tier'] in ('overlap-dropped', 'reject')]
    nl = [x for x in nl if x[0] not in notes.get('status', {}) or not notes['status'][x[0]].startswith('already')]
    sheets = [('Located', COLS, located, W),
              ('Candidates (verify)', COLS, cand, W),
              ('Conflicts', ['Bosch symbol', 'Type', 'Confidence', 'Located data address', 'Note'], conf, [34, 9, 12, 16, 90]),
              ('Hand-named to Bosch', ['Base XDF title', 'Address', 'Bosch symbol', 'English name', 'Confidence', 'A2L description'], named, [60, 11, 34, 40, 11, 60]),
              ('Unidentified tables', ['Record address', 'Type', 'Dims', 'X axis (raw)', 'Y axis (raw)', 'Data range (raw s16)', 'Target module #', 'Functions in same module', 'Possible A2L match (candidate)'], unk, [13, 8, 8, 45, 40, 22, 10, 40, 34]),
              ('Not located', ['Bosch symbol', 'English name', 'Type', 'Function', 'Reference address', 'Why not located', 'A2L description'], nl, [34, 40, 9, 26, 13, 48, 60])]
    tiers = collections.Counter(r[12] for r in located)
    summary = [('Target', f'SW {sw}  EPK {epk}'), ('Located (high confidence)', len(located)), ('  verified', tiers['verified']),
               ('  bracketed', tiers['bracketed']), ('  gap-aligned', tiers['gap-aligned']),
               ('  sibling-matched', tiers['sibling-matched']),
               ('  identical copy nearby', sum(1 for r in located if r[13])), ('Candidates (verify)', len(cand)),
               ('Conflicts with base XDF', len(conf)), ('Hand-named base entries identified', len(named)),
               ('Unidentified 16-bit tables', len(unk)), ('Not located', len(nl)),
               ('Excluded per-DTC diagnostic arrays', loc.n_dtc)]
    out_path = Path(out_path)
    try:
        if not xlsx: raise ImportError
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
    except ImportError:
        out_path = out_path.with_suffix('')
        out_path.mkdir(parents=True, exist_ok=True)
        for name, cols, rows, _ in sheets:
            with open(out_path / (name.split(' (')[0].replace(' ', '_') + '.csv'), 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f); w.writerow(cols); w.writerows(rows)
        with open(out_path / 'Summary.csv', 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows(summary)
        return str(out_path), summary
    H = Font(name='Arial', bold=True, color='FFFFFF'); HF = PatternFill('solid', start_color='1F3864'); BF = Font(name='Arial', size=10)
    wb = Workbook(); s0 = wb.active; s0.title = 'Summary'
    s0['A1'] = f'edc17_locator results - SW {sw}'; s0['A1'].font = Font(name='Arial', bold=True, size=14)
    for i, (k, v) in enumerate(summary, 3):
        s0.cell(row=i, column=1, value=k).font = BF; s0.cell(row=i, column=2, value=v).font = BF
    r0 = len(summary) + 5
    for i, t in enumerate(['Tiers: verified = own evidence at the address (code load width, valid map header/axes, or identical data);',
                           'bracketed = between verified neighbours at the same offset shift; gap-aligned = fitted inside a changed struct and data-confirmed;',
                           'sibling-matched = identical bytes and context of a sibling SW placement found exactly once in this build, then structure/load-width checked.',
                           'Candidates are lower confidence (roughly 75-83% on SW1037550612) - check each before use.',
                           'Run with --evaluate to measure accuracy on your own read.']):
        s0.cell(row=r0 + i, column=1, value=t).font = BF
    s0.column_dimensions['A'].width = 48; s0.column_dimensions['B'].width = 30
    for name, cols, rows, widths in sheets:
        ws = wb.create_sheet(name); ws.append(cols)
        for c in ws[1]: c.font = H; c.fill = HF; c.alignment = Alignment(wrap_text=True, vertical='center')
        for r in rows: ws.append(r)
        for rr in ws.iter_rows(min_row=2):
            for c in rr:
                c.font = BF
                if isinstance(c.value, str) and c.value.startswith('='): c.data_type = 's'
        ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions
        for i, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(i)].width = w
    wb.save(out_path)
    return str(out_path), summary
