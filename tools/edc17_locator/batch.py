#!/usr/bin/env python3
"""Two-stage batch run over several EDC17CP09 software versions.

Stage 1: edc17_locator on every bin (A2L reference + TriCore code tracing + struct DP + gap alignment).
Stage 2: sibling matching - a parameter placed in one SW is copied into another SW when its bytes plus
         context occur exactly once there, all matching siblings agree, and the target passes the
         structure / alignment / firmware-load-width checks.

  python3 batch.py --bins DIR_OR_FILES... --a2l-zip REF.zip [--repo REPO] [--out-version 2.1] -o OUT [--evaluate]

With --repo, each SW's newest XDF in REPO/SW<sw>_*/ is extended (legacy entries kept) and its README refreshed in OUT.
"""
from __future__ import annotations
import argparse, glob, json, re, shutil, sys, time, collections
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from a2l import load_reference, Reference, SZ  # noqa: E402
from locator import Locator, TIERS  # noqa: E402
import crossref, xdf_out, report  # noqa: E402

SWRE = re.compile(r'1037\d{6}')
SWRB = re.compile(rb'1037\d{6}')


def find_bins(items, prefer_bench=False):
    files = []
    for it in items:
        p = Path(it)
        files += sorted(p.rglob('*.bin')) + sorted(p.rglob('*.mpc')) if p.is_dir() else [Path(x) for x in sorted(glob.glob(it))]
    by_sw = {}
    for f in files:
        if f.stat().st_size not in (0x200000, 0x400000) or 'ext_flash' in f.name or 'eeprom' in f.name:
            continue
        raw = f.read_bytes()[:0x200000]
        m = SWRE.search(f.parent.name) or SWRE.search(f.name)
        det = SWRB.search(raw[0x180000:0x180100]) or SWRB.search(raw)
        sw = m.group() if m else (det.group().decode() if det else None)
        if not sw:
            print(f'  skip {f}: no SW id'); continue
        bench = 'bench' in f.name
        if sw in by_sw and (bench != prefer_bench):
            continue
        by_sw[sw] = (f, raw, det.group().decode() if det else None)
    return by_sw


def xdf_symbols(xdf_path, allnames):
    import xml.etree.ElementTree as ET
    out = {}
    for el in ET.parse(xdf_path).getroot().iter():
        if el.tag not in ('XDFTABLE', 'XDFCONSTANT'): continue
        t = el.findtext('title') or ''; ds = el.findtext('description') or ''
        bm = re.search(r'Bosch A2L(?: scalar)?:\s*([^,)\s]+)', ds); tm = re.search(r'\[([A-Za-z][A-Za-z0-9_\.]*)\]', t)
        sym = bm.group(1) if bm and bm.group(1) in allnames else (tm.group(1) if tm and tm.group(1) in allnames else None)
        if not sym: continue
        ed = el.find('EMBEDDEDDATA') if el.tag == 'XDFCONSTANT' else next((a.find('EMBEDDEDDATA') for a in el.findall('XDFAXIS') if a.get('id') == 'z'), None)
        out[sym] = ed.get('mmedaddress') if ed is not None else ''
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bins', nargs='+', required=True, help='directories or globs of 2 MB internal-flash reads (one per SW)')
    ap.add_argument('--a2l-zip', type=Path); ap.add_argument('--a2l', type=Path); ap.add_argument('--hex', type=Path)
    ap.add_argument('--repo', type=Path, help='repository root: extend SW<sw>_*/ XDFs and refresh their READMEs')
    ap.add_argument('--out-version', default=None, help='version label for rebuilt XDFs/READMEs, e.g. 2.1')
    ap.add_argument('--changelog', default=None, help='changelog line for refreshed READMEs')
    ap.add_argument('--translations', type=Path)
    ap.add_argument('--author', default='th3cavalry')
    ap.add_argument('--prefer-bench', action='store_true', help='when a SW has both, use the *bench* read instead of the plain one')
    ap.add_argument('--no-sibling', action='store_true', help='stage 1 only')
    ap.add_argument('--xdf-seeds', action='store_true', help='also seed stage 1 with A2L-named entries of the base XDF (off by default: '
                    'if the base XDF was itself produced by this tool, seeding with it inflates confidence tiers without new evidence)')
    ap.add_argument('--ctx', type=int, default=16, help='context bytes each side for sibling matching (default 16)')
    ap.add_argument('--min-sources', type=int, default=3, help='siblings that must independently agree on the address (default 3)')
    ap.add_argument('--evaluate', action='store_true', help='sibling-stage hold-out and firmware-width checks')
    ap.add_argument('-o', '--outdir', type=Path, default=Path('batch_out'))
    a = ap.parse_args(); t0 = time.time()
    if a.a2l or a.hex: txt, img, meta = load_reference(a2l_path=a.a2l, hex_path=a.hex)
    elif a.a2l_zip: txt, img, meta = load_reference(zip_path=a.a2l_zip)
    else: sys.exit('reference A2L/HEX required (--a2l-zip, or --a2l and --hex)')
    ref = Reference(txt, img); allnames = set(ref.chars) | set(ref.axes)
    trp = a.translations or (HERE.parent / 'a2l_translations_en.json')
    tr = json.loads(Path(trp).read_text(encoding='utf-8')) if Path(trp).exists() else {}
    bins = find_bins(a.bins, a.prefer_bench)
    print(f'reference: {len(ref.chars)} characteristics, {len(ref.ptrs)} modules; target SWs: {len(bins)}')
    runs = {}
    for sw, (f, raw, det) in sorted(bins.items()):
        if det and det != sw: print(f'  note: {f.name} identifies as {det} in its calibration; using folder SW {sw}')
        base = None
        if a.repo:
            cands = sorted(a.repo.glob(f'SW{sw}_*/*.xdf'))
            base = cands[-1] if cands else None
        probe = Locator(ref, raw, log=lambda *x: None)
        anchors = xdf_out.read_anchors(base, ref, probe)[0] if (base and a.xdf_seeds) else {}
        loc = Locator(ref, raw, anchors=anchors, log=lambda *x: None)
        res = loc.place()
        runs[sw] = dict(f=f, raw=raw, base=base, loc=loc, res=res)
        print(f'  stage 1 {sw}: ' + ', '.join(f'{k} {v}' for k, v in collections.Counter(r["tier"] for r in res.values() if r["tier"] in TIERS).items()) + f'  ({time.time() - t0:.0f}s)')
    if not a.no_sibling:
        for sw, R in runs.items():
            sibs = [(s, runs[s]['raw'], runs[s]['res']) for s in runs if s != sw]
            new = crossref.propagate(R['loc'], R['res'], sibs, ctx=a.ctx, min_sources=a.min_sources)
            strong = {n: r for n, r in new.items() if r['tier'] == 'sibling-matched'}
            weak = {n: r for n, r in new.items() if r['tier'] == 'sibling-candidate' and
                    (n not in R['res'] or R['res'][n]['tier'] not in ('one-sided', 'gap-candidate'))}
            R['stage2'] = strong
            R['res'] = {**R['res'], **weak, **strong}
            print(f'  stage 2 {sw}: +{len(strong)} sibling-matched ' + str(dict(collections.Counter(R['loc'].by[n]['kind'] for n in strong)))
                  + f', {len(weak)} sibling candidates (workbook only)')
    a.outdir.mkdir(parents=True, exist_ok=True)
    ev = []
    sys.path.insert(0, str(HERE.parent))
    try:
        from validate_xdf import validate_xdf
    except ImportError:
        validate_xdf = None
    for sw, R in sorted(runs.items()):
        loc, res, base = R['loc'], R['res'], R['base']
        epk = re.search(rb'\d+/\d+/EDC17[_A-Za-z0-9]*/[^\x00\xff]{4,40}', R['raw'][0x180000:0x1FE900])
        epk = epk.group().decode('latin1') if epk else '?'
        if base:
            folder = a.outdir / base.parent.name; folder.mkdir(parents=True, exist_ok=True)
            name = re.sub(r'_v\d+\.\d+\.xdf$', f'_v{a.out_version}.xdf', base.name) if a.out_version else base.name.replace('.xdf', '_located.xdf')
        else:
            folder = a.outdir / f'SW{sw}'; folder.mkdir(parents=True, exist_ok=True); name = f'SW{sw}_located.xdf'
        xp = folder / name
        stats, notes = xdf_out.build(loc, res, xp, base_xdf=base, tr=tr, sw=sw, epk=epk, author=a.author, version=a.out_version)
        R['in_xdf'] = xdf_symbols(xp, allnames); R['xp'] = xp
        rp, _ = report.build(loc, res, notes, a.outdir / f'SW{sw}_report.xlsx', tr=tr, sw=sw, epk=epk)
        vstat = None
        if validate_xdf:
            v = validate_xdf(xp, R['f']); vstat = 'PASS (0 errors)' if v['fail_count'] == 0 else f"FAIL ({v['fail_count']} issues)"
        if base and (base.parent / 'README.md').exists():
            shutil.copy(base.parent / 'README.md', folder / 'README.md')
            import readme_update
            n_s2 = sum(1 for n in R.get('stage2', {}) if notes['status'].get(n) == 'added')
            readme_update.refresh(folder / 'README.md', xp, a.out_version or 'next',
                                  a.changelog or f'Added {n_s2} sibling-matched Bosch A2L definitions (stage 2 of `edc17_locator`: '
                                  'unique byte-context match from sibling SW placements, verified for structure, alignment and firmware load width).',
                                  modules=len(loc.pp), code_loads=sum(len(v) for v in loc.TRA_all.values()), validator=vstat)
        added = collections.Counter(loc.by[n]['kind'] for n, s in notes['status'].items() if s == 'added')
        print(f'  {sw}: wrote {xp.name}  added {dict(added)}  validator: {vstat}')
        if a.evaluate and not a.no_sibling:
            sibs = [(s, runs[s]['raw'], {k: v for k, v in runs[s]['res'].items() if v['tier'] not in ('sibling-matched', 'sibling-candidate')}) for s in runs if s != sw]
            stage1 = {k: v for k, v in res.items() if v['tier'] not in ('sibling-matched', 'sibling-candidate')}
            ok, bad, by = crossref.holdout(loc, stage1, sibs, ctx=a.ctx, min_sources=a.min_sources)
            W = {'ld.b': 1, 'ld.bu': 1, 'ld.h': 2, 'ld.hu': 2, 'ld.w': 4}; wok = wbad = 0
            for n in R.get('stage2', {}):
                d = loc.by[n]
                if d['kind'] != 'VALUE': continue
                lds = [m for m in loc.TRA_all.get(R['stage2'][n]['addr'], ()) if m in W]
                if lds:
                    good = all(W[m] == SZ.get(d['z_dt'] or 'UWORD', 2) for m in lds)
                    wok += good; wbad += not good
            ev.append(dict(sw=sw, holdout_ok=ok, holdout_bad=bad, width_ok=wok, width_bad=wbad))
    if ev:
        lines = ['Sibling stage accuracy (stage-1 placements hidden and re-matched from siblings; width = firmware loads at new constants)']
        for e in ev:
            lines.append(f"  {e['sw']}: hold-out {e['holdout_ok']}/{e['holdout_ok'] + e['holdout_bad']} = {100 * e['holdout_ok'] / max(1, e['holdout_ok'] + e['holdout_bad']):.2f}%   "
                         f"width {e['width_ok']}/{e['width_ok'] + e['width_bad']}")
        T = sum(e['holdout_ok'] for e in ev), sum(e['holdout_bad'] for e in ev); Wt = sum(e['width_ok'] for e in ev), sum(e['width_bad'] for e in ev)
        lines.append(f'  ALL: hold-out {T[0]}/{sum(T)} = {100 * T[0] / max(1, sum(T)):.2f}%   width {Wt[0]}/{sum(Wt)} = {100 * Wt[0] / max(1, sum(Wt)):.1f}%')
        (a.outdir / 'sibling_evaluation.txt').write_text('\n'.join(lines) + '\n'); print('\n'.join(lines))
    try:
        import matrix
        matrix.build(runs, a.outdir / 'A2L_vs_XDF_by_SW.xlsx', tr=tr)
        print(f'  wrote {a.outdir / "A2L_vs_XDF_by_SW.xlsx"}')
    except ImportError:
        print('  openpyxl missing: cross-SW workbook skipped')
    print(f'done in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
