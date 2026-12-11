#!/usr/bin/env python3
"""Extended monotonic matcher for Bosch A2L shared-axis maps/curves (MapG/CurG) and key-module VALUE scalars."""
from __future__ import annotations
import bisect, json, sys
from pathlib import Path

from match_engine import (
    match_items_to_binary, unpack_vals, is_monotonic, z_similarity,
    find_all, lis_pairs, CAL_START, CAL_END,
)


def build_window_fn(inline_matches: list[dict], cal_len: int, pad: int = 0x8000, cal_start: int = CAL_START):
    lm_raw = [
        (m["ref_off"], m["tgt_off"] - cal_start)
        for m in inline_matches
        if m.get("match_tier") in ("A_EXACT_FULL", "B_EXACT_AXIS")
    ]
    landmarks = lis_pairs(lm_raw)
    lm_refs = [x[0] for x in landmarks]

    def get_win(ref_off: int, custom_pad: int | None = None):
        p = custom_pad if custom_pad is not None else pad
        if not landmarks:
            return 0, cal_len, cal_len // 2
        k = bisect.bisect_left(lm_refs, ref_off)
        if k == 0:
            r_ref, r_tgt = landmarks[0]
            exp = max(0, r_tgt - int((r_ref - ref_off) * 1.5))
            return max(0, exp - p * 2), min(cal_len, r_tgt + 0x2000), exp
        if k >= len(landmarks):
            l_ref, l_tgt = landmarks[-1]
            exp = min(cal_len, l_tgt + int((ref_off - l_ref) * 1.5))
            return max(0, l_tgt - 0x2000), min(cal_len, exp + p * 2), exp
        l_ref, l_tgt = landmarks[k - 1]
        r_ref, r_tgt = landmarks[k]
        frac = (ref_off - l_ref) / max(1, (r_ref - l_ref))
        exp = int(l_tgt + frac * (r_tgt - l_tgt))
        return max(0, l_tgt - p), min(cal_len, r_tgt + p), exp

    return get_win


def match_shared_and_scalars(ext_db: dict, inline_a2l_matches: list[dict], tgt_bin: bytes, cal_start: int = CAL_START, cal_end: int = CAL_END):
    cal = tgt_bin[cal_start:cal_end]
    cal_len = len(cal)
    get_win = build_window_fn(inline_a2l_matches, cal_len, pad=0x8000)

    # 1. Locate AXIS_PTS by exact [nx, pts...] header inside monotonic window
    axis_pts_db = ext_db["axis_pts"]
    matched_axes: dict[str, dict] = {}
    for name, ax in axis_pts_db.items():
        hdr = bytes.fromhex(ax["hdr_hex"])
        if len(hdr) < 6:
            continue
        lo, hi, exp = get_win(ax["p574_off"], custom_pad=0xA000)
        hits = find_all(cal, hdr, lo, hi)
        if not hits and len(hdr) >= 12:
            gh = find_all(cal, hdr, 0, cal_len)
            if len(gh) == 1:
                hits = gh
        if hits:
            best = min(hits, key=lambda p: abs(p - exp))
            matched_axes[name] = {
                "tgt_off": cal_start + best,
                "pts_addr": cal_start + best + ax["pts_rel"],
                "ax": ax,
            }

    # 2. Locate shared-axis MAP / CURVE Z-tables (require all referenced AXIS_PTS matched!)
    shared_matches = []
    for it in ext_db["shared_items"]:
        ax0_m = matched_axes.get(it["x_ref"])
        if not ax0_m:
            continue
        ax1_m = matched_axes.get(it["y_ref"]) if it["type"] == "MAP" else None
        if it["type"] == "MAP" and not ax1_m:
            continue

        zb = bytes.fromhex(it["z_hex"])
        n_z = it["nx"] * it["ny"]
        if len(zb) < 8:
            continue
        z_vals = unpack_vals(zb, 0, n_z, it["z_bits"], it["z_signed"])
        # Skip all-zero / all-FFFF factory stubs
        if len(set(z_vals)) == 1 and z_vals[0] in (0, -1, 0xFFFF, 0xFF):
            continue

        lo, hi, exp = get_win(it["p574_off"], custom_pad=0x8000)
        # Try exact Z bytes first (only if Z is non-constant, OR if constant and sits at exact relative offset from axis!)
        tgt_z_rel = None
        tier = None
        r_val = l1_val = 1.0

        # Check exact relative offset from primary AXIS_PTS first (super common in Bosch modules!)
        rel_from_ax0 = it["p574_off"] - ax0_m["ax"]["p574_off"]
        cand_rel = (ax0_m["tgt_off"] - cal_start) + rel_from_ax0
        if 0 <= cand_rel and cand_rel + len(zb) <= cal_len and (cand_rel & 1) == 0:
            tz = unpack_vals(cal, cand_rel, n_z, it["z_bits"], it["z_signed"])
            if not (len(set(tz)) == 1 and tz[0] in (0, -1, 0xFFFF, 0xFF)):
                if cal[cand_rel:cand_rel + len(zb)] == zb:
                    tgt_z_rel = cand_rel
                    tier = "S_REL_EXACT"
                else:
                    r, l1 = z_similarity(z_vals, tz)
                    if r >= 0.85 and l1 >= 0.82 and len(set(z_vals)) > 2:
                        tgt_z_rel = cand_rel
                        tier = "S_REL_CORR"
                        r_val, l1_val = r, l1

        # Otherwise search exact Z bytes in monotonic window (only for non-constant Z with len >= 16 bytes)
        if tgt_z_rel is None and len(zb) >= 16 and len(set(z_vals)) > 2:
            zhits = find_all(cal, zb, lo, hi)
            if zhits:
                tgt_z_rel = min(zhits, key=lambda p: abs(p - exp))
                tier = "S_WIN_EXACT"
        # Also try exact Z bytes globally if unique and >= 32 bytes (e.g. 16x16 or 8x8 map)
        if tgt_z_rel is None and len(zb) >= 32 and len(set(z_vals)) > 3:
            gh = find_all(cal, zb, 0, cal_len)
            if len(gh) == 1 and abs(gh[0] - (ax0_m["tgt_off"] - cal_start)) < 0x10000:
                tgt_z_rel = gh[0]
                tier = "S_GLOB_EXACT"

        if tgt_z_rel is not None:
            m = dict(it)
            m["tgt_z"] = cal_start + tgt_z_rel
            m["ax0_pts_addr"] = ax0_m["pts_addr"]
            m["ax0"] = ax0_m["ax"]
            if ax1_m:
                m["ax1_pts_addr"] = ax1_m["pts_addr"]
                m["ax1"] = ax1_m["ax"]
            m["match_tier"] = tier
            m["match_r"] = round(r_val, 4)
            m["match_l1"] = round(l1_val, 4)
            shared_matches.append(m)

    # 3. Locate key-module VALUE scalars via unique 26-byte surrounding context inside monotonic window
    scalar_matches = []
    seen_s_addr = set()
    for sc in ext_db["scalars"]:
        pre12 = bytes.fromhex(sc["pre12"])
        val = bytes.fromhex(sc["val_hex"])
        post12 = bytes.fromhex(sc["post12"])
        ctx = pre12 + val + post12
        lo, hi, exp = get_win(sc["p574_off"], custom_pad=0x8000)
        hits = []
        idx = max(0, lo)
        end = min(cal_len, hi)
        while idx < end:
            p = cal.find(ctx, idx, end)
            if p == -1:
                break
            hits.append(p + 12)
            idx = p + 1
        if len(hits) == 1:
            addr = cal_start + hits[0]
            align = max(1, sc["bits"] // 8)
            if (addr % align) == 0 and addr not in seen_s_addr:
                seen_s_addr.add(addr)
                m = dict(sc)
                m["tgt_addr"] = addr
                scalar_matches.append(m)

    return matched_axes, shared_matches, scalar_matches
