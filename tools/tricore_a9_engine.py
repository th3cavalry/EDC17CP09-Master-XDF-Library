#!/usr/bin/env python3
"""Bosch EDC17CP09 TriCore A9 calibration module pointer table & code-reference matcher."""
from __future__ import annotations
import bisect, json, re, struct, sys, time
from collections import defaultdict
from pathlib import Path
try:
    from capstone import Cs, CS_ARCH_TRICORE, CS_MODE_TRICORE_131
    HAS_CAPSTONE = True
except ImportError:
    Cs = CS_ARCH_TRICORE = CS_MODE_TRICORE_131 = None
    HAS_CAPSTONE = False

from match_engine import match_items_to_binary, unpack_vals, is_monotonic, z_similarity, lis_pairs, CAL_START, CAL_END

_MD = Cs(CS_ARCH_TRICORE, CS_MODE_TRICORE_131) if HAS_CAPSTONE else None


def find_a9_table(buf: bytes, cal_lo: int, cal_hi: int) -> tuple[int, list[int]]:
    """Locate the Bosch A9 calibration module pointer table in flash; return (table_off, list of file_offsets)."""
    best = (0, 0, 0)
    n = len(buf)
    i = 0
    while i < n - 4:
        w = struct.unpack_from("<I", buf, i)[0]
        if cal_lo <= w < cal_hi:
            start = i
            cnt = 0
            bad = 0
            j = i
            while j < n - 4:
                wj = struct.unpack_from("<I", buf, j)[0]
                if cal_lo <= wj < cal_hi:
                    cnt += 1
                    bad = 0
                else:
                    bad += 1
                    if bad > 0:
                        break
                j += 4
            end = j - bad * 4
            if cnt > best[0]:
                best = (cnt, start, end)
            i = j
        else:
            i += 4
    _, s, e = best
    raw = [struct.unpack_from("<I", buf, off)[0] for off in range(s, e, 4)]
    ptrs = [w - 0x80000000 for w in raw if cal_lo <= w < cal_hi]
    return s, ptrs


def extract_a9_code_refs(buf: bytes, code_lo: int, code_hi: int, num_mods: int) -> dict[int, dict[int, set[str]]]:
    """Fast TriCore scan for `ld.a aX, [a9]#(4*mod)` followed by `lea`/`ld.*` on `aX`.
    Returns {mod_idx: {field_offset: set_of_mnemonics}}.
    """
    refs: dict[int, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    if not HAS_CAPSTONE or _MD is None:
        return refs
    # In TriCore 32-bit BOL format, `ld.a a[a], [a[b]]off16` has op1=0x99 and b in bits [15:12].
    # For b == 9 (a9), byte[1] high nibble == 0x9!
    # Scan for byte0 == 0x99 and (byte1 >> 4) == 9 at 2-byte aligned offsets!
    mv = memoryview(buf)
    pos = code_lo
    end = code_hi - 8
    while pos < end:
        if mv[pos] == 0x99 and (mv[pos + 1] >> 4) == 9:
            # Disassemble short window (40 bytes = ~10-14 instructions) to resolve mod_idx and field offsets
            insns = list(_MD.disasm(buf[pos:pos + 44], 0x80000000 + pos))
            if insns and insns[0].mnemonic == "ld.a":
                op0 = insns[0].op_str
                m0 = re.match(r"(a\d+),\s*\[a9\](?:#(-?(?:0x[0-9a-fA-F]+|\d+)))?$", op0)
                if m0:
                    dst_reg = m0.group(1)
                    off_s = m0.group(2)
                    mod_byte_off = int(off_s, 0) if off_s else 0
                    if mod_byte_off >= 0 and (mod_byte_off & 3) == 0:
                        mod_idx = mod_byte_off // 4
                        if 0 <= mod_idx < num_mods:
                            # Track subsequent uses of dst_reg until dst_reg is overwritten or ret/j
                            pat_use = re.compile(rf"\[{dst_reg}\](?:#(-?(?:0x[0-9a-fA-F]+|\d+)))?")
                            for ins in insns[1:12]:
                                mn = ins.mnemonic
                                os_ = ins.op_str
                                if mn in ("ret", "rfe", "j", "ji"):
                                    break
                                mu = pat_use.search(os_)
                                if mu:
                                    foff = int(mu.group(1), 0) if mu.group(1) else 0
                                    if 0 <= foff < 0x8000:
                                        refs[mod_idx][foff].add(mn)
                                # Stop if dst_reg is overwritten (first operand)
                                if os_.startswith(dst_reg + ","):
                                    break
            pos += 4
        else:
            pos += 2
    return refs


def probe_inline_at(buf: bytes, off: int, mod_end: int) -> tuple[str, int, int, int, int, int] | None:
    """Check if buf[off] starts a valid Bosch inline 2D MAP or 1D CURVE (16-bit or 8-bit header) inside mod_end.
    Returns (kind, nx, ny, x_rel, y_rel, z_rel) or None.
    """
    if off < 0 or off + 8 > mod_end:
        return None
    # Try 16-bit 2D MAP: [nx, ny, X[nx], Y[ny], Z[nx*ny]]
    nx, ny = struct.unpack_from("<HH", buf, off)
    if 2 <= nx <= 64 and 2 <= ny <= 64:
        z_rel = 4 + 2 * (nx + ny)
        tot = z_rel + 2 * nx * ny
        if off + tot <= mod_end:
            xs = struct.unpack_from(f"<{nx}h", buf, off + 4)
            ys = struct.unpack_from(f"<{ny}h", buf, off + 4 + 2 * nx)
            xsu = struct.unpack_from(f"<{nx}H", buf, off + 4)
            ysu = struct.unpack_from(f"<{ny}H", buf, off + 4 + 2 * nx)
            if (is_monotonic(xs) or is_monotonic(xsu)) and (is_monotonic(ys) or is_monotonic(ysu)):
                if len(set(xs)) > 1 and len(set(ys)) > 1:
                    return ("MAP", nx, ny, 4, 4 + 2 * nx, z_rel)
    # Try 16-bit 1D CURVE: [nx, X[nx], Z[nx]]
    if 2 <= nx <= 64:
        z_rel = 2 + 2 * nx
        tot = z_rel + 2 * nx
        if off + tot <= mod_end:
            xs = struct.unpack_from(f"<{nx}h", buf, off + 2)
            xsu = struct.unpack_from(f"<{nx}H", buf, off + 2)
            if (is_monotonic(xs) or is_monotonic(xsu)) and len(set(xs)) > 1:
                return ("CURVE", nx, 1, 2, -1, z_rel)
    return None


def _axes_monotonic_ok(buf: bytes, cand_off: int, nx: int, ny: int, xr: int, yr: int, it: dict) -> bool:
    xb = int(it.get("x_bits", 16))
    xs = bool(it.get("x_signed", False))
    if xb not in (8, 16):
        return False
    xfmt = "<" + (("b" if xs else "B") if xb == 8 else ("h" if xs else "H")) * nx
    if cand_off + xr + nx * (xb // 8) > len(buf):
        return False
    xv = struct.unpack_from(xfmt, buf, cand_off + xr)
    if not all(xv[i] <= xv[i + 1] for i in range(len(xv) - 1)) or xv[0] == xv[-1]:
        return False
    if ny > 1 and yr >= 0:
        yb = int(it.get("y_bits", 16))
        ys = bool(it.get("y_signed", False))
        if yb not in (8, 16):
            return False
        yfmt = "<" + (("b" if ys else "B") if yb == 8 else ("h" if ys else "H")) * ny
        if cand_off + yr + ny * (yb // 8) > len(buf):
            return False
        yv = struct.unpack_from(yfmt, buf, cand_off + yr)
        if not all(yv[i] <= yv[i + 1] for i in range(len(yv) - 1)) or yv[0] == yv[-1]:
            return False
    return True

def align_and_match_modules(
    p574_bin: bytes, p574_ptrs: list[int], p574_refs: dict,
    a2l_inline: list[dict], ext_db: dict,
    tgt_bin: bytes, tgt_ptrs: list[int], tgt_refs: dict,
    already_inline: list[dict],
    extra_seeds: list[tuple[int, int]] | None = None,
    matched_axes: dict | None = None,
    ref_cal_end: int = 0x7FE78,
    tgt_cal_end: int = CAL_END,
):
    """Align P574 A9 modules to target SW A9 modules, then recover additional maps/curves/scalars inside matched modules!"""
    def mod_of(off, ptrs):
        k = bisect.bisect_right(ptrs, off) - 1
        return k if k >= 0 else -1

    # Group P574 A2L items by module
    p574_mods = defaultdict(lambda: {"inline": [], "shared": [], "scalars": []})
    for it in a2l_inline:
        p574_mods[mod_of(it["p574_off"], p574_ptrs)]["inline"].append(it)
    for it in ext_db["shared_items"]:
        p574_mods[mod_of(it["p574_off"], p574_ptrs)]["shared"].append(it)
    for it in ext_db["scalars"]:
        p574_mods[mod_of(it["p574_off"], p574_ptrs)]["scalars"].append(it)

    # Seed module alignment from already-matched inline A2L maps + shared + scalar seeds
    votes = defaultdict(int)
    for m in already_inline:
        pm = mod_of(m["p574_off"], p574_ptrs)
        tm = mod_of(m["tgt_off"], tgt_ptrs)
        if pm >= 0 and tm >= 0:
            votes[(pm, tm)] += 2
    for po, to in (extra_seeds or []):
        pm = mod_of(po, p574_ptrs)
        tm = mod_of(to, tgt_ptrs)
        if pm >= 0 and tm >= 0:
            votes[(pm, tm)] += 1
    best_per_pm = {}
    for (pm, tm), v in votes.items():
        if pm not in best_per_pm or v > best_per_pm[pm][1]:
            best_per_pm[pm] = (tm, v)
    mod_anchors = lis_pairs([(pm, tm) for pm, (tm, _) in best_per_pm.items()])
    aligned = dict(mod_anchors)

    # Step A: Fill 1-to-1 exact-gap & exact-size/code-ref module matches between adjacent anchors!
    def mod_size(ptrs, k, cap_end):
        return (ptrs[k + 1] - ptrs[k]) if k + 1 < len(ptrs) else (cap_end - ptrs[k])

    for idx in range(len(mod_anchors) - 1):
        pm_l, tm_l = mod_anchors[idx]
        pm_r, tm_r = mod_anchors[idx + 1]
        p_gap = pm_r - pm_l - 1
        t_gap = tm_r - tm_l - 1
        if p_gap <= 0 or t_gap <= 0:
            continue
        if p_gap == t_gap and p_gap <= 12:
            # Verify each 1-to-1 gap pair has compatible size or matching code field_offs!
            for d in range(1, p_gap + 1):
                pm = pm_l + d
                tm = tm_l + d
                psz = mod_size(p574_ptrs, pm, ref_cal_end)
                tsz = mod_size(tgt_ptrs, tm, tgt_cal_end)
                pr = set(p574_refs.get(pm, {}).keys())
                tr = set(tgt_refs.get(tm, {}).keys())
                overlap = len(pr & tr)
                if psz == tsz or (pr and overlap >= max(2, int(0.5 * len(pr)))):
                    aligned[pm] = tm
        elif p_gap <= 20 and t_gap <= 25:
            # Match by strong code-ref field_off overlap + identical module size!
            used_tm = set()
            last_tm = tm_l
            for pm in range(pm_l + 1, pm_r):
                psz = mod_size(p574_ptrs, pm, ref_cal_end)
                pr = set(p574_refs.get(pm, {}).keys())
                if len(pr) < 2:
                    continue
                best_c = None
                for tm in range(last_tm + 1, tm_r):
                    if tm in used_tm:
                        continue
                    tsz = mod_size(tgt_ptrs, tm, tgt_cal_end)
                    tr = set(tgt_refs.get(tm, {}).keys())
                    ov = len(pr & tr)
                    jacc = ov / max(1, len(pr | tr))
                    if (psz == tsz and jacc >= 0.45) or (ov >= 3 and jacc >= 0.65):
                        if best_c is None or jacc > best_c[0]:
                            best_c = (jacc, tm)
                if best_c is not None:
                    aligned[pm] = best_c[1]
                    used_tm.add(best_c[1])
                    last_tm = best_c[1]

    # Step A2: Extend alignment by +1 neighbor when rel=0 scalar ld.* matches AND rel=2 holds a monotonic curve of same type
    used_tms = set(aligned.values())
    for pm, tm in list(sorted(aligned.items())):
        pm2, tm2 = pm + 1, tm + 1
        if pm2 in aligned or tm2 in used_tms or pm2 >= len(p574_ptrs) or tm2 >= len(tgt_ptrs):
            continue
        p0 = p574_refs.get(pm2, {}).get(0, set())
        t0 = tgt_refs.get(tm2, {}).get(0, set())
        if not (p0 & t0):
            continue
        p_inls2 = p574_mods[pm2]["inline"]
        if len(p_inls2) == 1 and (p_inls2[0]["p574_off"] - p574_ptrs[pm2]) == 2:
            tb2 = tgt_ptrs[tm2]
            te2 = tb2 + mod_size(tgt_ptrs, tm2, tgt_cal_end)
            prb2 = probe_inline_at(tgt_bin, tb2 + 2, te2)
            if prb2 is not None and prb2[0] == p_inls2[0]["type"] and _axes_monotonic_ok(tgt_bin, tb2 + 2, prb2[1], prb2[2], prb2[3], prb2[4], p_inls2[0]):
                aligned[pm2] = tm2
                used_tms.add(tm2)

    # Step B: Inside every aligned (pm -> tm) module, recover missing inline MAP/CURVEs and VALUE scalars!
    already_p574_names = {m["name"] for m in already_inline}
    new_inline = []
    new_scalars = []

    for pm, tm in sorted(aligned.items()):
        p_base = p574_ptrs[pm]
        p_end = p574_ptrs[pm + 1] if pm + 1 < len(p574_ptrs) else ref_cal_end
        t_base = tgt_ptrs[tm]
        t_end = tgt_ptrs[tm + 1] if tm + 1 < len(tgt_ptrs) else tgt_cal_end
        psz = p_end - p_base
        tsz = t_end - t_base
        p_mod_refs = p574_refs.get(pm, {})
        t_mod_refs = tgt_refs.get(tm, {})

        # Find all CPU-referenced (via lea) valid inline maps/curves in target module tm!
        tgt_lea_offs = sorted(foff for foff, mns in t_mod_refs.items() if "lea" in mns)
        tgt_cpu_maps = []
        for foff in tgt_lea_offs:
            prb = probe_inline_at(tgt_bin, t_base + foff, t_end)
            if prb is not None:
                tgt_cpu_maps.append((foff, prb))

        # 1) Exact struct-offset recovery when module size is identical OR field_off matches CPU lea + exact dims!
        p_inls = sorted(p574_mods[pm]["inline"], key=lambda x: x["p574_off"])
        unmatched_p = [it for it in p_inls if it["name"] not in already_p574_names]
        used_tgt_offs = {m["tgt_off"] for m in already_inline if t_base <= m["tgt_off"] < t_end}

        still_unmatched_p = []
        for it in unmatched_p:
            rel = it["p574_off"] - p_base
            cand_off = t_base + rel
            # Check if exact same offset in target module has a valid Bosch inline header of matching type!
            if cand_off not in used_tgt_offs and cand_off + 8 <= t_end:
                prb = probe_inline_at(tgt_bin, cand_off, t_end)
                if prb is not None and prb[0] == it["type"]:
                    kind, nx, ny, xr, yr, zr = prb
                    same_dims = (nx == it["nx"] and ny == it["ny"])
                    has_lea = (rel in t_mod_refs and "lea" in t_mod_refs[rel])
                    rel0_ok = (rel == 2 and len(p_inls) == 1 and bool(p_mod_refs.get(0, set()) & t_mod_refs.get(0, set())))
                    if ((psz == tsz and same_dims) or (has_lea and same_dims) or (psz == tsz and has_lea) or rel0_ok) and _axes_monotonic_ok(tgt_bin, cand_off, nx, ny, xr, yr, it):
                        m = dict(it)
                        m["tgt_off"] = cand_off
                        m["nx"], m["ny"] = nx, ny
                        m["x_rel"], m["y_rel"], m["z_rel"] = xr, (yr if yr >= 0 else None), zr
                        m["hdr_len"] = zr
                        m["match_tier"] = "A9_EXACT_OFFSET"
                        m["match_r"] = 1.0
                        m["match_l1"] = 1.0
                        new_inline.append(m)
                        used_tgt_offs.add(cand_off)
                        continue
            still_unmatched_p.append(it)

        # 2) Sequence/order matching inside the SAME module using CPU-referenced (lea) maps!
        # E.g. if P574 module has N unmatched maps of type T and target module has the SAME N unused CPU-referenced maps of type T!
        for want_type in ("MAP", "CURVE"):
            p_rem = [it for it in still_unmatched_p if it["type"] == want_type]
            t_rem = [(foff, prb) for foff, prb in tgt_cpu_maps if prb[0] == want_type and (t_base + foff) not in used_tgt_offs]
            if not p_rem or not t_rem:
                continue
            # Require exact 1-to-1 count match inside this single module (with compatible dimensions or single-map module!)
            if len(p_rem) == len(t_rem):
                all_dims_ok = all((p["nx"] == prb[1] and p["ny"] == prb[2]) for p, (_, prb) in zip(p_rem, t_rem))
                if all_dims_ok or len(p_rem) == 1:
                    for it, (foff, prb) in zip(p_rem, t_rem):
                        kind, nx, ny, xr, yr, zr = prb
                        if not _axes_monotonic_ok(tgt_bin, t_base + foff, nx, ny, xr, yr, it):
                            continue
                        m = dict(it)
                        m["tgt_off"] = t_base + foff
                        m["nx"], m["ny"] = nx, ny
                        m["x_rel"], m["y_rel"], m["z_rel"] = xr, (yr if yr >= 0 else None), zr
                        m["hdr_len"] = zr
                        m["match_tier"] = "A9_MOD_SEQ" if all_dims_ok else "A9_MOD_SINGLE"
                        m["match_r"] = 1.0
                        m["match_l1"] = 1.0
                        new_inline.append(m)
                        used_tgt_offs.add(t_base + foff)

        # 3) Key-module VALUE scalars inside identical-size modules (or exact same offset + same TriCore ld.* instruction width!)
        width_mn = {
            (8, False): {"ld.bu"}, (8, True): {"ld.b"},
            (16, False): {"ld.hu"}, (16, True): {"ld.h"},
            (32, False): {"ld.w"}, (32, True): {"ld.w"},
        }
        for sc in p574_mods[pm]["scalars"]:
            rel = sc["p574_off"] - p_base
            if not (0 <= rel <= tsz - sc["bits"] // 8):
                continue
            want_mns = width_mn.get((sc["bits"], sc["signed"]), set())
            t_mns = t_mod_refs.get(rel, set())
            p_mns = p_mod_refs.get(rel, set())
            # Require either exact identical module size + confirmed ld.* OR both P574 and target execute exact matching ld.* at rel!
            if (psz == tsz and (t_mns & want_mns)) or ((p_mns & want_mns) and (t_mns & want_mns)):
                m = dict(sc)
                if ((t_base + rel) % max(1, sc["bits"] // 8)) != 0:
                    continue
                m["tgt_addr"] = t_base + rel
                m["match_tier"] = "A9_CODE_REF"
                new_scalars.append(m)

    # 4) Recover shared-axis (MapG/CurG) maps inside aligned modules at exact offset with confirmed TriCore lea!
    new_shared = []
    if matched_axes:
        for pm, tm in sorted(aligned.items()):
            p_base = p574_ptrs[pm]
            p_end = p574_ptrs[pm + 1] if pm + 1 < len(p574_ptrs) else ref_cal_end
            t_base = tgt_ptrs[tm]
            t_end = tgt_ptrs[tm + 1] if tm + 1 < len(tgt_ptrs) else tgt_cal_end
            psz = p_end - p_base; tsz = t_end - t_base
            t_mod_refs = tgt_refs.get(tm, {})
            p_mod_refs = p574_refs.get(pm, {})
            for it in p574_mods[pm]["shared"]:
                ax0_m = matched_axes.get(it["x_ref"])
                if not ax0_m: continue
                ax1_m = matched_axes.get(it["y_ref"]) if it["type"] == "MAP" else None
                if it["type"] == "MAP" and not ax1_m: continue
                rel = it["p574_off"] - p_base
                z_len = it["nx"] * it["ny"] * (it["z_bits"] // 8)
                if not (0 <= rel and rel + z_len <= tsz): continue
                has_t_lea = ("lea" in t_mod_refs.get(rel, set()))
                has_p_lea = ("lea" in p_mod_refs.get(rel, set()))
                if (psz == tsz and has_t_lea) or (has_p_lea and has_t_lea):
                    m = dict(it)
                    m["tgt_z"] = t_base + rel
                    m["ax0_pts_addr"] = ax0_m["pts_addr"]
                    m["ax0"] = ax0_m["ax"]
                    if ax1_m:
                        m["ax1_pts_addr"] = ax1_m["pts_addr"]
                        m["ax1"] = ax1_m["ax"]
                    m["match_tier"] = "A9_SHARED_LEA"
                    m["match_r"] = 1.0
                    m["match_l1"] = 1.0
                    new_shared.append(m)

    return aligned, new_inline, new_scalars, new_shared
