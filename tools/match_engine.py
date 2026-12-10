#!/usr/bin/env python3
"""Monotonic anchor + axis-header + Z-correlation matcher for Bosch EDC17CP09 binaries."""
from __future__ import annotations
import bisect, json, math, struct, sys
from pathlib import Path

CAL_START = 0x180000
CAL_END = 0x1FE900


def unpack_vals(buf: bytes, off: int, n: int, bits: int, signed: bool) -> list[int]:
    sz = bits // 8
    fmt = {1: ("b" if signed else "B"), 2: ("h" if signed else "H"), 4: ("i" if signed else "I")}[sz]
    return list(struct.unpack_from("<" + fmt * n, buf, off))


def is_monotonic(vals: list[int]) -> bool:
    if len(vals) < 2:
        return True
    return all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)) or \
           all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))


def z_similarity(v1: list[int], v2: list[int]) -> tuple[float, float]:
    """Return (pearson_r, norm_l1_sim) in [0, 1] range."""
    n = len(v1)
    if n == 0 or len(v2) != n:
        return 0.0, 0.0
    if v1 == v2:
        return 1.0, 1.0
    span = max(max(v1) - min(v1), max(v2) - min(v2), 1)
    l1 = sum(abs(a - b) for a, b in zip(v1, v2)) / (n * span)
    l1_sim = max(0.0, 1.0 - l1)
    m1 = sum(v1) / n
    m2 = sum(v2) / n
    d1 = [a - m1 for a in v1]
    d2 = [b - m2 for b in v2]
    den = math.sqrt(sum(x * x for x in d1) * sum(y * y for y in d2))
    if den == 0:
        r = 1.0 if (max(v1) == min(v1) and max(v2) == min(v2)) else 0.0
    else:
        r = sum(x * y for x, y in zip(d1, d2)) / den
    return r, l1_sim


def lis_pairs(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Longest strictly increasing subsequence by target_off, given sorted ref_off."""
    if not pairs:
        return []
    pairs = sorted(pairs, key=lambda x: x[0])
    tails: list[int] = []
    tail_idx: list[int] = []
    prev = [-1] * len(pairs)
    for i, (_, tgt) in enumerate(pairs):
        k = bisect.bisect_left(tails, tgt)
        if k == len(tails):
            tails.append(tgt)
            tail_idx.append(i)
        else:
            tails[k] = tgt
            tail_idx[k] = i
        if k > 0:
            prev[i] = tail_idx[k - 1]
    res = []
    cur = tail_idx[-1]
    while cur != -1:
        res.append(pairs[cur])
        cur = prev[cur]
    res.reverse()
    return res


def find_all(haystack: bytes, needle: bytes, lo: int, hi: int) -> list[int]:
    hits = []
    idx = max(0, lo)
    end = min(len(haystack), hi)
    while idx < end:
        p = haystack.find(needle, idx, end)
        if p == -1:
            break
        if (p & 1) == 0:  # Bosch 16-bit maps are 2-byte aligned
            hits.append(p)
        idx = p + 2
    return hits


def scan_candidate_headers(cal: bytes) -> dict[tuple[str, int, int], list[int]]:
    """Pre-index all valid inline 16-bit Bosch map/curve headers in cal by (type, nx, ny)."""
    # Fast scan for 2D (nx, ny) and 1D (nx) 16-bit monotonic inline headers
    idx: dict[tuple[str, int, int], list[int]] = {}
    n = len(cal)
    # Pre-unpack all uint16/int16 words for speed
    u16 = struct.unpack_from(f"<{n // 2}H", cal, 0)
    s16 = struct.unpack_from(f"<{n // 2}h", cal, 0)
    nw = len(u16)
    for w in range(nw - 6):
        nx = u16[w]
        if 2 <= nx <= 64:
            # Check 2D MAP: [nx, ny, x[nx], y[ny], z[nx*ny]]
            ny = u16[w + 1]
            if 2 <= ny <= 64 and w + 2 + nx + ny + nx * ny <= nw:
                xs = s16[w + 2:w + 2 + nx]
                if xs[0] != xs[-1] and (all(xs[i] <= xs[i + 1] for i in range(nx - 1)) or all(xs[i] >= xs[i + 1] for i in range(nx - 1))):
                    ys = s16[w + 2 + nx:w + 2 + nx + ny]
                    if ys[0] != ys[-1] and (all(ys[i] <= ys[i + 1] for i in range(ny - 1)) or all(ys[i] >= ys[i + 1] for i in range(ny - 1))):
                        idx.setdefault(("MAP", nx, ny), []).append(w * 2)
            # Check 1D CURVE: [nx, x[nx], z[nx]]
            if 3 <= nx <= 64 and w + 1 + 2 * nx <= nw:
                xs = s16[w + 1:w + 1 + nx]
                if xs[0] != xs[-1] and (all(xs[i] <= xs[i + 1] for i in range(nx - 1)) or all(xs[i] >= xs[i + 1] for i in range(nx - 1))):
                    idx.setdefault(("CURVE", nx, 1), []).append(w * 2)
    return idx


def match_items_to_binary(ref_items: list[dict], tgt_bin: bytes, cal_start: int = CAL_START, cal_end: int = CAL_END) -> list[dict]:
    """Match reference inline items into tgt_bin[cal_start:cal_end]."""
    cal = tgt_bin[cal_start:cal_end]
    cal_len = len(cal)

    # Precompute decoded bytes & ref Z values
    prep = []
    for it in ref_items:
        hdr = bytes.fromhex(it["hdr_hex"])
        zb = bytes.fromhex(it["z_hex"])
        full = hdr + zb
        n_z = it["nx"] * it["ny"]
        z_vals = unpack_vals(zb, 0, n_z, it["z_bits"], it["z_signed"])
        prep.append((it, hdr, zb, full, z_vals))

    # Step 1: Unique full-byte matches as monotonic landmarks (len >= 16 bytes)
    raw_landmarks = []
    for i, (it, hdr, zb, full, z_vals) in enumerate(prep):
        if len(full) < 16:
            continue
        if len(set(z_vals)) <= 1:
            continue  # skip constant tables as landmarks
        hits = find_all(cal, full, 0, cal_len)
        if len(hits) == 1:
            raw_landmarks.append((it["ref_off"], hits[0]))

    landmarks = lis_pairs(raw_landmarks)
    lm_refs = [x[0] for x in landmarks]

    def get_window(ref_off: int, pad: int = 0x8000) -> tuple[int, int, int]:
        """Return (lo, hi, expected_tgt_off) in cal-relative coords."""
        if not landmarks:
            return 0, cal_len, cal_len // 2
        k = bisect.bisect_left(lm_refs, ref_off)
        if k == 0:
            r_ref, r_tgt = landmarks[0]
            exp = max(0, r_tgt - (r_ref - ref_off))
            return max(0, exp - pad * 2), min(cal_len, r_tgt + 0x1000), exp
        if k >= len(landmarks):
            l_ref, l_tgt = landmarks[-1]
            exp = min(cal_len, l_tgt + (ref_off - l_ref))
            return max(0, l_tgt - 0x1000), min(cal_len, exp + pad * 2), exp
        l_ref, l_tgt = landmarks[k - 1]
        r_ref, r_tgt = landmarks[k]
        frac = (ref_off - l_ref) / max(1, (r_ref - l_ref))
        exp = int(l_tgt + frac * (r_tgt - l_tgt))
        lo = max(0, l_tgt - pad)
        hi = min(cal_len, r_tgt + pad)
        return lo, hi, exp

    # Step 2: Pre-scan candidate headers for Tier C fallback
    hdr_index = scan_candidate_headers(cal)

    candidates = []  # (score, tier, ref_idx, tgt_cal_off, z_r, l1_sim)
    for i, (it, hdr, zb, full, z_vals) in enumerate(prep):
        lo, hi, exp = get_window(it["ref_off"])
        # Tier A: exact full bytes in window
        hits = find_all(cal, full, lo, hi)
        if not hits and len(full) >= 24:
            # Also allow slightly outside window if unique globally
            ghits = find_all(cal, full, 0, cal_len)
            if len(ghits) == 1 and abs(ghits[0] - exp) < 0x12000:
                hits = ghits
        if hits:
            best = min(hits, key=lambda p: abs(p - exp))
            # Check structural sanity
            candidates.append((100.0 - abs(best - exp) / 1e6, "A_EXACT_FULL", i, best, 1.0, 1.0))
            continue

        # Tier B: exact axis-header bytes in window (require hdr >= 8 bytes for curves, >= 12 for maps)
        min_hdr = 12 if it["type"] == "MAP" else 8
        if len(hdr) >= min_hdr:
            ahits = find_all(cal, hdr, lo, hi)
            if ahits:
                best_score = -1.0
                best_tuple = None
                for p in ahits:
                    if p + len(full) > cal_len:
                        continue
                    tz = unpack_vals(cal, p + len(hdr), it["nx"] * it["ny"], it["z_bits"], it["z_signed"])
                    # Reject erased/filler flash
                    if len(set(tz)) == 1 and tz[0] in (-1, 0xFFFF, 0xFF, 0) and len(set(z_vals)) > 1:
                        continue
                    r, l1 = z_similarity(z_vals, tz)
                    dist_pen = min(0.35, abs(p - exp) / 40000.0)
                    # Require stronger Z agreement if multiple hits share the same axis header
                    sc = 0.55 * max(0.0, r) + 0.45 * l1 - dist_pen
                    if len(ahits) == 1 and abs(p - exp) < 0x4000:
                        sc += 0.25
                    if sc > best_score:
                        best_score = sc
                        best_tuple = (80.0 + sc * 10.0, "B_EXACT_AXIS", i, p, r, l1)
                if best_tuple is not None:
                    _, _, _, p, r, l1 = best_tuple
                    # Threshold: unique in tight window OR decent Z similarity
                    if (len(ahits) == 1 and abs(p - exp) < 0x8000 and (r >= 0.40 or l1 >= 0.60 or len(hdr) >= 20)) or (r >= 0.70 and l1 >= 0.70) or (len(hdr) >= 20 and abs(p - exp) < 0x6000 and r >= 0.50 and l1 >= 0.60):
                        candidates.append(best_tuple)
                        continue

        # Tier C: same dimensions (nx, ny) + high Z correlation inside tight window (16-bit inline only)
        if it["x_bits"] == 16 and it["z_bits"] == 16 and (it["type"] == "MAP" and it["nx"] * it["ny"] >= 16 or it["type"] == "CURVE" and it["nx"] >= 6):
            if len(set(z_vals)) > 2:
                key = (it["type"], it["nx"], it["ny"])
                pool = hdr_index.get(key, [])
                # Tight window around exp
                tlo = max(lo, exp - 0x4000)
                thi = min(hi, exp + 0x4000)
                j0 = bisect.bisect_left(pool, tlo)
                j1 = bisect.bisect_right(pool, thi)
                best_sc = -1.0
                best_c = None
                for p in pool[j0:j1]:
                    if p + len(full) > cal_len:
                        continue
                    # Also check axis similarity!
                    ax_len = len(hdr) - (4 if it["type"] == "MAP" else 2)
                    ax_off = 4 if it["type"] == "MAP" else 2
                    ref_ax = unpack_vals(hdr, ax_off, ax_len // 2, 16, it["x_signed"])
                    tgt_ax = unpack_vals(cal, p + ax_off, ax_len // 2, 16, it["x_signed"])
                    ax_r, ax_l1 = z_similarity(ref_ax, tgt_ax)
                    if ax_l1 < 0.80:
                        continue
                    tz = unpack_vals(cal, p + len(hdr), it["nx"] * it["ny"], 16, it["z_signed"])
                    r, l1 = z_similarity(z_vals, tz)
                    if r >= 0.88 and l1 >= 0.82:
                        sc = 0.5 * r + 0.3 * l1 + 0.2 * ax_l1 - abs(p - exp) / 50000.0
                        if sc > best_sc:
                            best_sc = sc
                            best_c = (60.0 + sc * 10.0, "C_SHAPE_CORR", i, p, r, l1)
                if best_c is not None:
                    candidates.append(best_c)

    # Step 3: Greedy non-overlapping 1-to-1 assignment (highest confidence first)
    candidates.sort(key=lambda x: x[0], reverse=True)
    occupied = bytearray(cal_len)
    matched = []
    for score, tier, ref_idx, p, r, l1 in candidates:
        it, hdr, zb, full, _ = prep[ref_idx]
        end = p + len(full)
        if any(occupied[p:end]):
            continue
        occupied[p:end] = b"\x01" * len(full)
        m = dict(it)
        m["tgt_off"] = cal_start + p
        m["match_tier"] = tier
        m["match_r"] = round(r, 4)
        m["match_l1"] = round(l1, 4)
        m["match_score"] = round(score, 2)
        matched.append(m)

    matched.sort(key=lambda x: x["tgt_off"])
    return matched, len(landmarks)
