"""Structural matcher for inline maps/curves (adapted from tools/match_engine.py with find_all fixed)."""
from __future__ import annotations
import bisect, math, struct


def unpack_vals(buf, off, n, bits, signed):
    f = {1: 'b', 2: 'h', 4: 'i'}[bits // 8]
    return list(struct.unpack_from('<' + (f if signed else f.upper()) * n, buf, off))


def z_similarity(v1, v2):
    n = len(v1)
    if n == 0 or len(v2) != n:
        return 0.0, 0.0
    if v1 == v2:
        return 1.0, 1.0
    span = max(max(v1) - min(v1), max(v2) - min(v2), 1)
    l1 = max(0.0, 1.0 - sum(abs(a - b) for a, b in zip(v1, v2)) / (n * span))
    m1, m2 = sum(v1) / n, sum(v2) / n
    d1 = [a - m1 for a in v1]; d2 = [b - m2 for b in v2]
    den = math.sqrt(sum(x * x for x in d1) * sum(y * y for y in d2))
    r = (1.0 if (max(v1) == min(v1) and max(v2) == min(v2)) else 0.0) if den == 0 else sum(x * y for x, y in zip(d1, d2)) / den
    return r, l1


def lis_pairs(pairs):
    if not pairs:
        return []
    pairs = sorted(pairs)
    tails, tidx, prev = [], [], [-1] * len(pairs)
    for i, (_, t) in enumerate(pairs):
        k = bisect.bisect_left(tails, t)
        if k == len(tails):
            tails.append(t); tidx.append(i)
        else:
            tails[k] = t; tidx[k] = i
        prev[i] = tidx[k - 1] if k else -1
    out, c = [], tidx[-1]
    while c != -1:
        out.append(pairs[c]); c = prev[c]
    return out[::-1]


def find_all(h, nd, lo, hi):
    out, i, e = [], max(0, lo), min(len(h), hi)
    while True:
        p = h.find(nd, i, e)
        if p < 0:
            return out
        out.append(p); i = p + 1


def match_items(items, tgt, cal_start, cal_end):
    """items: dicts with name,type,ref_off,hdr,z,nx,ny,z_bits,z_signed. Returns list of (name, tgt_off, tier)."""
    cal = tgt[cal_start:cal_end]; L = len(cal)
    prep = []
    for it in items:
        full = it['hdr'] + it['z']
        prep.append((it, full, unpack_vals(it['z'], 0, it['nx'] * it['ny'], it['z_bits'], it['z_signed'])))
    raw = []
    for it, full, zv in prep:
        if len(full) >= 16 and len(set(zv)) > 1:
            h = find_all(cal, full, 0, L)
            if len(h) == 1:
                raw.append((it['ref_off'], h[0]))
    lm = lis_pairs(raw); lr = [x[0] for x in lm]

    def win(ro, pad=0x8000):
        if not lm:
            return 0, L, L // 2
        k = bisect.bisect_left(lr, ro)
        if k == 0:
            r0, t0 = lm[0]; e = max(0, t0 - (r0 - ro)); return max(0, e - 2 * pad), min(L, t0 + 0x1000), e
        if k >= len(lm):
            r0, t0 = lm[-1]; e = min(L, t0 + (ro - r0)); return max(0, t0 - 0x1000), min(L, e + 2 * pad), e
        (r0, t0), (r1, t1) = lm[k - 1], lm[k]
        e = int(t0 + (ro - r0) / max(1, r1 - r0) * (t1 - t0)); return max(0, t0 - pad), min(L, t1 + pad), e
    cands = []
    for i, (it, full, zv) in enumerate(prep):
        lo, hi, e = win(it['ref_off'])
        h = find_all(cal, full, lo, hi)
        if not h and len(full) >= 24:
            g = find_all(cal, full, 0, L)
            if len(g) == 1 and abs(g[0] - e) < 0x12000:
                h = g
        if h:
            p = min(h, key=lambda q: abs(q - e)); cands.append((100 - abs(p - e) / 1e6, 'A', i, p)); continue
        hdr = it['hdr']
        if len(hdr) >= (12 if it['type'] == 'MAP' else 8):
            ah = find_all(cal, hdr, lo, hi); best = None
            for p in ah:
                if p + len(full) > L:
                    continue
                tz = unpack_vals(cal, p + len(hdr), it['nx'] * it['ny'], it['z_bits'], it['z_signed'])
                if len(set(tz)) == 1 and tz[0] in (-1, 0, 0xFF, 0xFFFF) and len(set(zv)) > 1:
                    continue
                r, l1 = z_similarity(zv, tz)
                sc = 0.55 * max(0, r) + 0.45 * l1 - min(0.35, abs(p - e) / 40000)
                if len(ah) == 1 and abs(p - e) < 0x4000:
                    sc += 0.25
                if best is None or sc > best[0]:
                    best = (sc, p, r, l1)
            if best:
                sc, p, r, l1 = best
                if (len(ah) == 1 and abs(p - e) < 0x8000 and (r >= .4 or l1 >= .6)) or (r >= .7 and l1 >= .7):
                    cands.append((80 + 10 * sc, 'B', i, p))
    cands.sort(reverse=True); occ = bytearray(L); out = []
    for _s, tier, i, p in cands:
        it, full, _ = prep[i]
        if any(occ[p:p + len(full)]):
            continue
        occ[p:p + len(full)] = b'\x01' * len(full)
        out.append((it['name'], cal_start + p, tier))
    return out
