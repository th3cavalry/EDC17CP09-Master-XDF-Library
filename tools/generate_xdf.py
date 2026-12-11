#!/usr/bin/env python3
"""Generate a validated TunerPro XDF definition from a BMW Bosch EDC17CP09 2 MB internal flash binary
and a paired Bosch factory ASAP2 (.a2l) + Intel HEX (.hex) reference archive.

Usage:
    python3 tools/generate_xdf.py path/to/ecu_2mb_internal_flash.bin
"""
from __future__ import annotations
import argparse
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from a2l_parser import load_a2l_and_hex, parse_a2l_database
from match_engine import match_items_to_binary, unpack_vals, is_monotonic
from match_ext import match_shared_and_scalars
from tricore_a9_engine import HAS_CAPSTONE, find_a9_table, extract_a9_code_refs, align_and_match_modules
from xdf_builder import (
    bosch_category,
    load_translations,
    make_inline_xdftable,
    make_scalar_xdfconstant,
    make_shared_xdftable,
)
from validate_xdf import validate_xdf

DEFAULT_ZIP = TOOLS_DIR.parent / "Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip"
DISCLAIMER = (
    "Auto-generated calibration-only XDF (2 MB internal PFlash). Work in progress; "
    "we assume no liability for damage to your ECU, engine, or vehicle. Use at your own risk, "
    "verify all addresses, axes, scaling, and checksums before flashing. "
    "No tuning or emissions removal support."
)


def detect_binary_info(buf: bytes) -> tuple[str, str]:
    """Extract Bosch SW ID (1037xxxxxx) and EPK string from a 2 MB internal flash binary."""
    sws = re.findall(rb"1037[0-9]{6}", buf[0x180000:0x1FF000])
    if not sws:
        sws = re.findall(rb"1037[0-9]{6}", buf)
    sw_id = sws[-1].decode("ascii") if sws else "UNKNOWN"
    epks = re.findall(rb"[0-9A-Za-z_/]{3,20}EDC17[_A-Za-z0-9/.\-]{4,40}", buf)
    epk = epks[0].decode("latin1") if epks else "EDC17CP09"
    return sw_id, epk


def detect_ref_regions(ref_bin: bytes, inline_items: list[dict]) -> tuple[int, int, int, int]:
    """Infer reference calibration and code address ranges from parsed A2L offsets."""
    if not inline_items:
        return 0x80020000, 0x80080000, 0x080000, 0x1FFE00
    lo_off = min(it["p574_off"] for it in inline_items)
    hi_off = max(it["p574_off"] + it["total_len"] for it in inline_items)
    # P574 pre-production has calibration at 0x20000..0x80000 and code at 0x80000..0x1FFE00;
    # production builds have code at 0x20000..0x17FF00 and calibration at 0x180000..0x1FF000.
    if hi_off <= 0x100000:
        cal_lo = 0x80000000 + (lo_off & ~0xFFFF)
        cal_hi = 0x80000000 + ((hi_off + 0xFFFF) & ~0xFFFF)
        return cal_lo, cal_hi, cal_hi - 0x80000000, 0x1FFE00
    return 0x80180000, 0x801FF000, 0x020000, 0x17FF00


def z_is_valid_nonfiller(buf: bytes, addr: int, n_elem: int, bits: int, signed: bool, cal_start: int, cal_end: int) -> bool:
    if not (cal_start <= addr and addr + n_elem * max(1, bits // 8) <= cal_end):
        return False
    vals = unpack_vals(buf, addr, n_elem, bits, signed)
    if n_elem > 1 and len(set(vals)) == 1 and vals[0] in (0, -1, 0xFFFF, 0xFF):
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Generate a validated TunerPro XDF from a 2 MB Bosch EDC17CP09 internal flash binary and factory A2L+HEX."
    )
    ap.add_argument("binary", type=Path, help="Path to target 2 MB internal flash binary (.bin / .mpc)")
    ap.add_argument("-o", "--output", type=Path, default=None, help="Output .xdf file path (default: auto-named in current dir)")
    ap.add_argument("--a2l-zip", type=Path, default=None, help=f"Zip archive containing paired .a2l and .hex (default: {DEFAULT_ZIP.name})")
    ap.add_argument("--a2l", type=Path, default=None, help="Path to standalone Bosch .a2l file (use with --hex)")
    ap.add_argument("--hex", type=Path, default=None, help="Path to paired Intel .hex or 2 MB .bin file (use with --a2l)")
    ap.add_argument("--translations", type=Path, default=None, help="Optional JSON symbol translation map (default: tools/a2l_translations_en.json)")
    ap.add_argument("--no-a9", action="store_true", help="Disable TriCore A9 calibration module code-reference matching")
    ap.add_argument("--no-validate", action="store_true", help="Skip automatic post-generation validation")
    ap.add_argument("--cal-start", type=lambda x: int(x, 0), default=0x180000, help="Target calibration start offset (default: 0x180000)")
    ap.add_argument("--cal-end", type=lambda x: int(x, 0), default=0x1FE900, help="Target calibration end offset (default: 0x1FE900)")
    ap.add_argument("--code-start", type=lambda x: int(x, 0), default=0x020000, help="Target TriCore code start offset (default: 0x020000)")
    ap.add_argument("--code-end", type=lambda x: int(x, 0), default=0x17FF00, help="Target TriCore code end offset (default: 0x17FF00)")
    args = ap.parse_args()

    t0 = time.time()
    if not args.binary.exists():
        print(f"ERROR: Target binary not found: {args.binary}", file=sys.stderr)
        return 1

    raw_tgt = args.binary.read_bytes()
    if len(raw_tgt) == 0x200000:
        tgt_bin = raw_tgt
    elif len(raw_tgt) == 0x400000:
        print("Note: Input is 4 MB (combined internal + external flash); using first 2 MB internal PFlash (0x000000-0x1FFFFF).")
        tgt_bin = raw_tgt[:0x200000]
    else:
        print(
            f"ERROR: Expected a 2 MB (2,097,152 bytes) TC1796 internal PFlash read "
            f"(or 4 MB combined bench read), got {len(raw_tgt):,} bytes.",
            file=sys.stderr,
        )
        return 1

    sw_id, epk = detect_binary_info(tgt_bin)
    print(f"Target binary: {args.binary.name} | SW={sw_id} | EPK={epk}")

    # Load A2L + HEX reference
    if args.a2l or args.hex:
        if not (args.a2l and args.hex):
            print("ERROR: --a2l and --hex must be provided together.", file=sys.stderr)
            return 1
        a2l_text, ref_bin, ref_meta = load_a2l_and_hex(a2l_path=args.a2l, hex_path=args.hex)
    else:
        zip_path = args.a2l_zip or DEFAULT_ZIP
        if not zip_path.exists():
            print(
                f"ERROR: Reference A2L+HEX archive not found at {zip_path}.\n"
                f"Pass --a2l-zip <archive.zip> or --a2l <file.a2l> --hex <file.hex>.",
                file=sys.stderr,
            )
            return 1
        a2l_text, ref_bin, ref_meta = load_a2l_and_hex(zip_path=zip_path)

    print(f"Parsing A2L reference ({ref_meta['a2l_name']} + {ref_meta['hex_name']})...")
    inline_items, ext_db = parse_a2l_database(a2l_text, ref_bin)
    print(
        f"  Parsed {len(inline_items)} inline maps/curves, {len(ext_db['axis_pts'])} shared axes, "
        f"{len(ext_db['shared_items'])} shared-axis maps, {len(ext_db['scalars'])} key-module scalars."
    )

    tr_map = load_translations(args.translations)
    cal_start, cal_end = args.cal_start, args.cal_end

    # Stage 1: Inline landmark + axis-header + Z-correlation matching
    matched_inline, n_lm = match_items_to_binary(inline_items, tgt_bin, cal_start=cal_start, cal_end=cal_end)
    print(f"[Stage 1] Inline landmark/correlation matched: {len(matched_inline)} maps/curves ({n_lm} landmarks)")

    # Stage 2: Shared-axis AXIS_PTS + MapG/CurG + 26-byte context scalar matching
    matched_axes, matched_shared, matched_scalars = match_shared_and_scalars(ext_db, matched_inline, tgt_bin, cal_start=cal_start, cal_end=cal_end)
    print(
        f"[Stage 2] Shared-axis & context matched: {len(matched_axes)} axes, "
        f"{len(matched_shared)} shared maps/curves, {len(matched_scalars)} scalars"
    )

    # Stage 3: TriCore A9 calibration module pointer table + Capstone code-reference matching
    a9_inline: list[dict] = []
    a9_shared: list[dict] = []
    a9_scalars: list[dict] = []
    if args.no_a9:
        print("[Stage 3] TriCore A9 code-reference matching disabled (--no-a9).")
    elif not HAS_CAPSTONE:
        print("[Stage 3] Skipped TriCore A9 code-reference matching (install optional `capstone` for extra coverage).")
    else:
        ref_cal_lo, ref_cal_hi, ref_code_lo, ref_code_hi = detect_ref_regions(ref_bin, inline_items)
        _, ref_ptrs = find_a9_table(ref_bin, ref_cal_lo, ref_cal_hi)
        _, tgt_ptrs = find_a9_table(tgt_bin, 0x80000000 + cal_start, 0x80000000 + min(cal_end + 0x1000, 0x200000))
        if ref_ptrs and tgt_ptrs:
            ref_refs = extract_a9_code_refs(ref_bin, ref_code_lo, ref_code_hi, len(ref_ptrs))
            tgt_refs = extract_a9_code_refs(tgt_bin, args.code_start, args.code_end, len(tgt_ptrs))
            seeds = [(x["p574_off"], x["tgt_z"]) for x in matched_shared] + [
                (x["p574_off"], x["tgt_addr"]) for x in matched_scalars
            ]
            aligned, a9_inline, a9_scalars, a9_shared = align_and_match_modules(
                ref_bin, ref_ptrs, ref_refs, inline_items, ext_db,
                tgt_bin, tgt_ptrs, tgt_refs, matched_inline,
                extra_seeds=seeds, matched_axes=matched_axes,
                ref_cal_end=ref_cal_hi - 0x80000000, tgt_cal_end=cal_end,
            )
            print(
                f"[Stage 3] TriCore A9 code-reference matched: {len(aligned)}/{len(ref_ptrs)} modules aligned, "
                f"+{len(a9_inline)} inline maps, +{len(a9_shared)} shared maps, +{len(a9_scalars)} scalars"
            )
        else:
            print("[Stage 3] Could not locate TriCore A9 module pointer table; continuing with Stages 1-2.")

    # Merge shared & scalar results (dedup by name)
    seen_sh = {x["name"] for x in matched_shared}
    for x in a9_shared:
        if x["name"] not in seen_sh:
            matched_shared.append(x)
            seen_sh.add(x["name"])

    seen_sc = {x["name"] for x in matched_scalars}
    for x in a9_scalars:
        if x["name"] not in seen_sc:
            matched_scalars.append(x)
            seen_sc.add(x["name"])

    # Stage 4: Build clean, overlap-free TunerPro XDF
    root = ET.Element("XDFFORMAT", version="1.70")
    hdr = ET.SubElement(root, "XDFHEADER")
    ET.SubElement(hdr, "flags").text = "0x1"
    ET.SubElement(hdr, "deftitle").text = f"BMW EDC17CP09 SW {sw_id} (Auto-Generated from Bosch A2L)"
    ET.SubElement(hdr, "description").text = (
        f"Calibration-only XDF (0x{cal_start:X}-0x{cal_end:X}) generated for SW {sw_id} ({epk}) "
        f"from {ref_meta['a2l_name']}. {DISCLAIMER}"
    )
    ET.SubElement(hdr, "author").text = "EDC17CP09 Master XDF Generator"
    ET.SubElement(hdr, "baseoffset", offset="0", subtract="0")
    ET.SubElement(
        hdr, "DEFAULTS",
        datasizeinbits="16", sigdigits="2", outputtype="1", signed="0", lsbfirst="1", float="0",
    )
    ET.SubElement(
        hdr, "REGION",
        type="0xFFFFFFFF", startaddress="0x0", size="0x200000", regionflags="0x0",
        name="Internal Flash (2MB)", desc="TC1796 Internal PFlash",
    )

    cat_map: dict[str, int] = {}

    def get_cat(name: str) -> int:
        if name not in cat_map:
            cat_map[name] = len(cat_map) + 1
        return cat_map[name]

    z_occ = bytearray(cal_end - cal_start)
    ax_occ = bytearray(cal_end - cal_start)

    def aligned_ok(addr: int, bits: int) -> bool:
        eb = max(1, bits // 8)
        return eb < 2 or (addr % eb) == 0

    def claim_table(z_addr: int, z_bytes: int, ax_spans: list[tuple[int, int]]) -> bool:
        zrel = z_addr - cal_start
        if zrel < 0 or zrel + z_bytes > len(z_occ):
            return False
        if any(z_occ[zrel:zrel + z_bytes]) or any(ax_occ[zrel:zrel + z_bytes]):
            return False
        for aa, ab in ax_spans:
            arel = aa - cal_start
            if arel < 0 or arel + ab > len(z_occ):
                return False
            if any(z_occ[arel:arel + ab]):
                return False
        z_occ[zrel:zrel + z_bytes] = b"\x01" * z_bytes
        for aa, ab in ax_spans:
            arel = aa - cal_start
            ax_occ[arel:arel + ab] = b"\x01" * ab
        return True

    def claim_const(addr: int, n_bytes: int) -> bool:
        rel = addr - cal_start
        if rel < 0 or rel + n_bytes > len(z_occ):
            return False
        if any(z_occ[rel:rel + n_bytes]) or any(ax_occ[rel:rel + n_bytes]):
            return False
        z_occ[rel:rel + n_bytes] = b"\x01" * n_bytes
        return True

    table_els: list[ET.Element] = []
    const_els: list[ET.Element] = []
    uid = 0x1000
    seen_names: set[str] = set()

    # Emit inline maps/curves (Stage 1 + Stage 3 A9)
    for m in matched_inline + a9_inline:
        if m["name"] in seen_names:
            continue
        z_addr = m["tgt_off"] + m["z_rel"]
        n_el = m["nx"] * m["ny"]
        z_blen = n_el * max(1, m["z_bits"] // 8)
        if not z_is_valid_nonfiller(tgt_bin, z_addr, n_el, m["z_bits"], m["z_signed"], cal_start, cal_end):
            continue
        # Double-check axis monotonicity
        if not aligned_ok(z_addr, m["z_bits"]):
            continue
        x_addr = m["tgt_off"] + m["x_rel"]
        if not aligned_ok(x_addr, m["x_bits"]):
            continue
        xv = unpack_vals(tgt_bin, x_addr, m["nx"], m["x_bits"], m["x_signed"])
        if len(set(xv)) <= 1 or not is_monotonic(xv):
            continue
        ax_spans = [(x_addr, m["nx"] * max(1, m["x_bits"] // 8))]
        if m["type"] == "MAP":
            y_addr = m["tgt_off"] + m["y_rel"]
            if not aligned_ok(y_addr, m["y_bits"]):
                continue
            yv = unpack_vals(tgt_bin, y_addr, m["ny"], m["y_bits"], m["y_signed"])
            if len(set(yv)) <= 1 or not is_monotonic(yv):
                continue
            ax_spans.append((y_addr, m["ny"] * max(1, m["y_bits"] // 8)))
        if not claim_table(z_addr, z_blen, ax_spans):
            continue
        cid = get_cat(bosch_category(m["name"], m.get("fn", "")))
        table_els.append(make_inline_xdftable(uid, cid, m, tr_map))
        uid += 1
        seen_names.add(m["name"])

    # Emit shared-axis maps/curves
    for m in matched_shared:
        if m["name"] in seen_names:
            continue
        z_addr = m["tgt_z"]
        n_el = m["nx"] * m["ny"]
        z_blen = n_el * max(1, m["z_bits"] // 8)
        if not z_is_valid_nonfiller(tgt_bin, z_addr, n_el, m["z_bits"], m["z_signed"], cal_start, cal_end):
            continue
        if not aligned_ok(z_addr, m["z_bits"]):
            continue
        ax0 = m["ax0"]
        if not aligned_ok(m["ax0_pts_addr"], ax0["bits"]):
            continue
        xv = unpack_vals(tgt_bin, m["ax0_pts_addr"], ax0["nx"], ax0["bits"], ax0["signed"])
        if len(set(xv)) <= 1 or not is_monotonic(xv):
            continue
        ax_spans = [(m["ax0_pts_addr"], ax0["nx"] * max(1, ax0["bits"] // 8))]
        if m["type"] == "MAP":
            ax1 = m["ax1"]
            if not aligned_ok(m["ax1_pts_addr"], ax1["bits"]):
                continue
            yv = unpack_vals(tgt_bin, m["ax1_pts_addr"], ax1["nx"], ax1["bits"], ax1["signed"])
            if len(set(yv)) <= 1 or not is_monotonic(yv):
                continue
            ax_spans.append((m["ax1_pts_addr"], ax1["nx"] * max(1, ax1["bits"] // 8)))
        if not claim_table(z_addr, z_blen, ax_spans):
            continue
        cid = get_cat(bosch_category(m["name"], m.get("fn", "")))
        table_els.append(make_shared_xdftable(uid, cid, m, tr_map))
        uid += 1
        seen_names.add(m["name"])

    # Emit key-module scalar constants
    for sc in matched_scalars:
        if sc["name"] in seen_names:
            continue
        addr = sc["tgt_addr"]
        sz = max(1, sc["bits"] // 8)
        if not aligned_ok(addr, sc["bits"]) or not claim_const(addr, sz):
            continue
        cid = get_cat(bosch_category(sc["name"], sc.get("fn", "")))
        const_els.append(make_scalar_xdfconstant(uid, cid, sc, tr_map))
        uid += 1
        seen_names.add(sc["name"])

    for cname, cid in sorted(cat_map.items(), key=lambda kv: kv[1]):
        ET.SubElement(hdr, "CATEGORY", index=f"0x{cid - 1:X}", name=cname)
    for el in table_els:
        root.append(el)
    for cel in const_els:
        root.append(cel)

    out_path = args.output or Path(f"BMW_EDC17CP09_SW{sw_id}_generated.xdf")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(out_path, encoding="utf-8", xml_declaration=True)

    elapsed = time.time() - t0
    print(
        f"\nGenerated {out_path} in {elapsed:.2f}s: "
        f"{len(table_els)} tables, {len(const_els)} constants ({len(cat_map)} categories)."
    )

    if not args.no_validate:
        vr = validate_xdf(out_path, args.binary, cal_start=cal_start, cal_end=cal_end)
        print(
            f"Validation: OOB={len(vr['oob'])} Overlaps={len(vr['overlaps'])} "
            f"HdrMismatch={len(vr['hdr_mismatches'])} NonMono={len(vr['non_monotonic'])} "
            f"SciEq={len(vr['sci_equations'])} BadCat={vr['bad_categories']} DupUID={vr['dup_uids']} -> "
            + ("PASS (0 errors)" if vr["fail_count"] == 0 else f"FAIL ({vr['fail_count']} issues)")
        )
        if vr["fail_count"] != 0:
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
