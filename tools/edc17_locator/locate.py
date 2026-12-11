#!/usr/bin/env python3
"""edc17_locator: find every Bosch A2L parameter in a BMW EDC17CP09 (TC1796) 2 MB flash read.

  python3 locate.py READ.bin [--xdf BASE.xdf] [-o OUTDIR] [--evaluate]

Writes <OUTDIR>/SW<sw>_located.xdf, SW<sw>_report.xlsx (or CSVs) and SW<sw>_placements.json.
"""
from __future__ import annotations
import argparse, json, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from a2l import load_reference, Reference, load_hex  # noqa: E402
from locator import Locator, TIERS  # noqa: E402
import xdf_out, report  # noqa: E402


def first_existing(*paths):
    for p in paths:
        if p and Path(p).exists():
            return Path(p)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('read', type=Path, help='2 MB internal flash read (.bin), or a 4 MB bench read (first 2 MB used)')
    ap.add_argument('--xdf', type=Path, help='existing XDF for this SW to extend (its A2L-named entries also seed the search)')
    ap.add_argument('-o', '--outdir', type=Path, default=Path('locator_out'))
    ap.add_argument('--a2l-zip', type=Path, help='zip containing one Bosch .a2l + one matching .hex/.bin')
    ap.add_argument('--a2l', type=Path, help='Bosch .a2l file (use with --hex)')
    ap.add_argument('--hex', type=Path, help='matching Bosch .hex or .bin image (use with --a2l)')
    ap.add_argument('--translations', type=Path, help='symbol -> {title, desc} JSON (default: tools/a2l_translations_en.json)')
    ap.add_argument('--sw', type=str, default=None, help='override auto-detected Bosch SW ID (e.g. 1037550612)')
    ap.add_argument('--author', type=str, default='th3cavalry', help='XDF author field for fresh XDFs')
    ap.add_argument('--cal-start', type=lambda x: int(x, 0), default=0x180000)
    ap.add_argument('--cal-end', type=lambda x: int(x, 0), default=0x1FE900)
    ap.add_argument('--code-start', type=lambda x: int(x, 0), default=0x020000)
    ap.add_argument('--code-end', type=lambda x: int(x, 0), default=None, help='default: --cal-start')
    ap.add_argument('--no-xdf-seeds', action='store_true', help='use the base XDF only as the file to extend, not as evidence')
    ap.add_argument('--no-xlsx', action='store_true', help='write CSV files instead of an .xlsx workbook')
    ap.add_argument('--evaluate', action='store_true', help='also run the accuracy self-checks (about 4x runtime)')
    a = ap.parse_args()
    t0 = time.time()
    raw = a.read.read_bytes()
    if len(raw) not in (0x200000, 0x400000):
        sys.exit(f'expected a 2 MB (or 4 MB) read, got {len(raw):,} bytes')
    prod = raw[:0x200000]
    cal = prod[a.cal_start:a.cal_end]
    if a.sw:
        sw = a.sw
    else:
        sw = (re.search(rb'1037\d{6}', prod[a.cal_start:a.cal_start + 0x100]) or re.search(rb'1037\d{6}', cal) or re.search(rb'1037\d{6}', prod))
        sw = sw.group().decode() if sw else 'UNKNOWN'
    epk = re.search(rb'\d+/\d+/EDC17[_A-Za-z0-9]*/[^\x00\xff]{4,40}', cal)
    epk = epk.group().decode('latin1') if epk else '?'
    print(f'target: {a.read.name}  SW {sw}  EPK {epk}')
    if a.a2l or a.hex:
        a2l_text, img, meta = load_reference(a2l_path=a.a2l, hex_path=a.hex)
    else:
        z = first_existing(a.a2l_zip)
        if not z:
            sys.exit('reference A2L/HEX required: pass --a2l-zip <archive.zip> or both --a2l <file.a2l> and --hex <file.hex> (proprietary Bosch reference files are not hosted in this repository)')
        a2l_text, img, meta = load_reference(zip_path=z)
    ref = Reference(a2l_text, img)
    print(f"reference: {meta['a2l']} + {meta['hex']}: {len(ref.chars)} characteristics, {len(ref.axes)} axes, {len(ref.ptrs)} modules")
    trp = first_existing(a.translations, HERE.parent / 'a2l_translations_en.json', HERE / 'a2l_translations_en.json')
    tr = json.loads(trp.read_text(encoding='utf-8')) if trp else {}
    kw = dict(cal_lo=a.cal_start, cal_hi=a.cal_end, code=(a.code_start, a.code_end))
    probe = Locator(ref, prod, log=lambda *x: None, **kw)
    anchors, dups = ({}, set())
    if a.xdf:
        anchors, dups = xdf_out.read_anchors(a.xdf, ref, probe)
        print(f'base XDF: {len(anchors)} usable A2L-named anchors ({len(dups)} duplicated symbols ignored)')
    loc = Locator(ref, prod, anchors={} if a.no_xdf_seeds else anchors, **kw)
    res = loc.place()
    a.outdir.mkdir(parents=True, exist_ok=True)
    xp = a.outdir / f'SW{sw}_located.xdf'
    stats, notes = xdf_out.build(loc, res, xp, base_xdf=a.xdf, tr=tr, sw=sw, epk=epk, author=a.author)
    rp, summary = report.build(loc, res, notes, a.outdir / f'SW{sw}_report.xlsx', tr=tr, sw=sw, epk=epk, anchors=anchors, xlsx=not a.no_xlsx)
    js = {n: dict(tier=r['tier'], addr=f"0x{r['addr']:X}", data_addr=f"0x{xdf_out.data_addr(loc, loc.by[n], r['addr']):X}" if r['tier'] in TIERS else None,
                  ambiguous_copy=r.get('ambiguous_copy', False), xdf_status=notes['status'].get(n)) for n, r in res.items()
          if r['tier'] not in ('reject', 'overlap-dropped')}
    (a.outdir / f'SW{sw}_placements.json').write_text(json.dumps(js, indent=1))
    for k, v in summary: print(f'  {k:40s} {v}')
    print(f'  XDF entries added: {dict(stats)}; CurTKL fixes: {len(notes["fixed"])}; hand-named identified: {len(notes["named"])}')
    print(f'wrote {xp}\nwrote {rp}\nwrote {a.outdir / f"SW{sw}_placements.json"}   ({time.time() - t0:.0f}s)')
    if a.evaluate:
        import evaluate
        lines = evaluate.evaluate(ref, prod, anchors, kw)
        (a.outdir / f'SW{sw}_evaluation.txt').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
