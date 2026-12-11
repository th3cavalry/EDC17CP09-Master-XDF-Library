"""Accuracy self-checks on a target read (no ground truth needed)."""
from __future__ import annotations
import collections, random
from a2l import SZ
from locator import Locator, TIERS

W = {'ld.b': 1, 'ld.bu': 1, 'ld.h': 2, 'ld.hu': 2, 'ld.w': 4}


def evaluate(ref, prod, anchors, kw, log=print):
    out = []
    # 1) place WITHOUT code evidence, then check against the firmware's actual load widths
    L1 = Locator(ref, prod, anchors={}, use_code=False, log=lambda *a: None, **kw); r1 = L1.place()
    st = collections.Counter()
    for n, p in r1.items():
        d = L1.by[n]
        if d['kind'] != 'VALUE' or p['tier'] not in TIERS + ('one-sided',): continue
        lds = [m for m in L1.TRA_all.get(p['addr'], ()) if m in W]
        if lds: st[(p['tier'], all(W[m] == SZ.get(d['z_dt'] or 'UWORD', 2) for m in lds))] += 1
    out.append('Independent check: placed without code evidence, compared with the width the firmware loads at that address')
    for t in ('verified', 'bracketed', 'gap-aligned', 'one-sided'):
        ok, bad = st[(t, True)], st[(t, False)]
        if ok + bad: out.append(f'  {t:12s} {ok}/{ok + bad} = {100 * ok / (ok + bad):.1f}%')
    # 2) agreement with base-XDF anchors when those are withheld
    if anchors:
        L2 = Locator(ref, prod, anchors={}, log=lambda *a: None, **kw); r2 = L2.place()
        st = collections.Counter()
        for n, a in anchors.items():
            p = r2.get(n)
            if p and p['tier'] in TIERS + ('one-sided',): st[(p['tier'], p['addr'] == a)] += 1
        out.append('Agreement with base-XDF symbols (withheld from seeding; base XDF errors count against this)')
        for t in ('verified', 'bracketed', 'gap-aligned', 'one-sided'):
            ok, bad = st[(t, True)], st[(t, False)]
            if ok + bad: out.append(f'  {t:12s} {ok}/{ok + bad} = {100 * ok / (ok + bad):.1f}%')
    # 3) gap-fill hold-out
    L3 = Locator(ref, prod, anchors=anchors, log=lambda *a: None, **kw); L3.place()
    good = {n: p for n, p in L3.final.items() if p['tier'] in ('verified', 'bracketed')}
    random.seed(7); ok = bad = miss = 0
    for mod, ch in L3.chains.items():
        idx = [i for i, d in enumerate(ch) if d['name'] in good]
        for k in range(1, len(idx) - 1):
            if random.random() > 0.25: continue
            hide = {ch[idx[k]]['name']}
            placed = {n: p for n, p in good.items() if n not in hide}
            occ = bytearray(0x200000)
            for p in placed.values(): occ[p['addr']:p['addr'] + max(1, p['len'])] = b'\x01' * max(1, p['len'])
            for prevd, run, nextd in L3._runs(ch, placed):
                if not hide & {d['name'] for d in run}: continue
                w = L3._window(prevd, run, nextd, placed)
                if not w: continue
                res = L3._align_gap(run, *w, occ)
                for n in hide:
                    r = res.get(n)
                    if not r: miss += 1; continue
                    d = L3.by[n]; strong = d['kind'] in ('AXIS_PTS', 'VAL_BLK') or prod[r['addr']:r['addr'] + r['len']] == ref.bin[d['off']:d['off'] + r['len']]
                    if not strong: continue
                    if r['addr'] == good[n]['addr']: ok += 1
                    else: bad += 1
    if ok + bad:
        out.append(f'Gap-alignment hold-out (data-confirmed tier): {ok}/{ok + bad} = {100 * ok / (ok + bad):.1f}% correct ({miss} not recovered)')
    for line in out: log(line)
    return out
