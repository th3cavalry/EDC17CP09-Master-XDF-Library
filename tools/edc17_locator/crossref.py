"""Stage 2: place parameters by matching sibling-SW placements (unique byte context) into the target build."""
from __future__ import annotations
import collections
from locator import TIERS

BASE_TIERS = ('verified', 'bracketed', 'gap-aligned')   # only first-stage placements are propagated (no chaining)


def _window(sib_bin, r, ctx):
    a, ln = r['addr'], max(1, r['len'])
    if a - ctx < 0:
        return None
    return sib_bin[a - ctx:a + ln + ctx]


def propagate(loc, res, siblings, ctx=16, min_distinct=6, min_sources=3):
    """loc/res: target Locator and its stage-1 result dict. siblings: list of (sw, bin, res).
    Returns {name: placement} for parameters newly placed by sibling matching."""
    b = loc.b; lo, hi = loc.CAL_LO, loc.CAL_HI; cal = b[lo:hi]
    claimed = bytearray(0x200000)
    for n, r in res.items():
        if r['tier'] in BASE_TIERS:
            claimed[r['addr']:r['addr'] + max(1, r['len'])] = b'\x01' * max(1, r['len'])
    out = {}
    names = [d['name'] for d in loc.E if not (d['name'] in res and res[d['name']]['tier'] in BASE_TIERS)]
    for n in names:
        d = loc.by[n]; hits = collections.defaultdict(list)
        for sw, sbin, sres in siblings:
            r = sres.get(n)
            if not r or r['tier'] not in BASE_TIERS:
                continue
            w = _window(sbin, r, ctx)
            if w is None or len(set(w)) < min_distinct:
                continue
            p = cal.find(w)
            if p < 0 or cal.find(w, p + 1) >= 0:
                continue
            hits[lo + p + ctx].append(sw)
        if len(hits) != 1:
            continue                       # no unique hit, or siblings disagree
        a, srcs = next(iter(hits.items()))
        sc, ver, ln, info = loc.evidence(d, a)
        if sc <= -1:                       # invalid structure, misaligned, or contradicted by firmware load width
            continue
        if any(claimed[a:a + max(1, ln)]):
            continue
        if len(srcs) < min_sources:        # 1-2 agreeing siblings measured ~83-85% on hold-out; 3+ measured ~97%
            out[n] = dict(addr=a, len=ln, score=sc, tier='sibling-candidate', shift=None, verified=False,
                          info=info, sources=srcs)
            continue
        claimed[a:a + max(1, ln)] = b'\x01' * max(1, ln)
        out[n] = dict(addr=a, len=ln, score=sc, tier='sibling-matched', shift=None, verified=False,
                      info=info, sources=srcs)
    # identical-copy flag, same rule as stage 1
    for n, r in out.items():
        if r['tier'] != 'sibling-matched':
            r['ambiguous_copy'] = False; continue
        dk = loc.by[n]['kind']; amb = False
        if dk != 'VALUE' and r['len'] >= 6:
            blob = b[r['addr']:r['addr'] + r['len']]; s0, s1 = max(lo, r['addr'] - 0x800), min(hi, r['addr'] + 0x800)
            q = b.find(blob, s0, s1)
            while q != -1:
                if q != r['addr'] and (q - r['addr']) % 2 == 0:
                    amb = True; break
                q = b.find(blob, q + 1, s1)
        r['ambiguous_copy'] = amb
    return out


def holdout(loc, res, siblings, ctx=16, min_sources=3):
    """Hide each first-stage placement in turn (all at once is equivalent: windows come from siblings) and
    check that sibling matching puts it back at the same address. Returns (correct, wrong)."""
    hidden = {n: r for n, r in res.items() if r['tier'] in BASE_TIERS}
    empty = {n: r for n, r in res.items() if r['tier'] not in BASE_TIERS}
    b = loc.b; lo, hi = loc.CAL_LO, loc.CAL_HI; cal = b[lo:hi]
    ok = bad = 0; by = collections.Counter()
    for n, r0 in hidden.items():
        d = loc.by[n]; hits = collections.defaultdict(set)
        for sw, sbin, sres in siblings:
            r = sres.get(n)
            if not r or r['tier'] not in BASE_TIERS: continue
            w = _window(sbin, r, ctx)
            if w is None or len(set(w)) < 6: continue
            p = cal.find(w)
            if p < 0 or cal.find(w, p + 1) >= 0: continue
            hits[lo + p + ctx].add(sw)
        if len(hits) != 1: continue
        a, srcs = next(iter(hits.items()))
        if len(srcs) < min_sources: continue
        if loc.evidence(d, a)[0] <= -1: continue
        good = a == r0['addr']; ok += good; bad += not good; by[(d['kind'], good)] += 1
    return ok, bad, by
