#!/usr/bin/env python3
"""Standalone validator for TunerPro XDF definitions against a 2 MB Bosch EDC17CP09 internal flash binary."""
from __future__ import annotations
import argparse
import ast
import operator
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def safe_eval_eq(eq: str, x: float) -> float:
    """Safely evaluate a TunerPro arithmetic MATH equation without using eval()."""
    tree = ast.parse(eq.strip(), mode="eval")

    def _walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in ("X", "x"):
            return float(x)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](_walk(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            return _BIN_OPS[type(node.op)](_walk(node.left), _walk(node.right))
        raise ValueError(f"Disallowed expression node in MATH equation: {type(node).__name__}")

    return _walk(tree)


def _read_vals(data: bytes, addr: int, n: int, bits: int, signed: bool) -> list[int]:
    fmt = {8: ("b" if signed else "B"), 16: ("h" if signed else "H"), 32: ("i" if signed else "I")}[bits]
    return list(struct.unpack_from("<" + fmt * n, data, addr))


def validate_xdf(
    xdf_path: Path,
    bin_path: Path,
    cal_start: int = 0x180000,
    cal_end: int = 0x1FE900,
) -> dict:
    """Validate an XDF against its target 2 MB internal flash binary and return a summary report."""
    raw = bin_path.read_bytes()
    if len(raw) == 0x400000:
        data = raw[:0x200000]
    elif len(raw) == 0x200000:
        data = raw
    else:
        raise ValueError(f"Expected 2 MB (0x200000) or 4 MB (0x400000) flash binary, got {len(raw):,} bytes.")

    xdf_bytes = xdf_path.read_bytes()
    schema_issues: list[str] = []
    if xdf_bytes.lstrip().startswith(b"<?xml"):
        schema_issues.append("XML declaration <?xml ...?> present (TunerPro V5 expects <!-- Written ... --> + <XDFFORMAT>)")
    if any(b > 0x7F for b in xdf_bytes):
        schema_issues.append("Raw non-ASCII UTF-8 bytes present (use XML numeric character references &#nnn; for TunerPro V5 ANSI compatibility)")
    root = ET.fromstring(xdf_bytes.decode("utf-8", errors="replace"))
    hdr = root.find("XDFHEADER")
    if hdr is None:
        raise ValueError("Missing XDFHEADER element in XDF.")
    if hdr.find("baseoffset") is not None:
        schema_issues.append("Lowercase <baseoffset> in XDFHEADER (use uppercase <BASEOFFSET> for TunerPro V5 1.60/1.70)")
    if hdr.find("BASEOFFSET") is None:
        schema_issues.append("Missing <BASEOFFSET> in XDFHEADER")

    valid_cats = {str(int(c.get("index"), 16) + 1): c.get("name") for c in hdr.findall("CATEGORY")}
    used_cats: set[str] = set()
    seen_uids: set[str] = set()
    seen_bosch: set[str] = set()
    z_occ = bytearray(len(data))
    z_non_axis_occ = bytearray(len(data))
    axis_spans: list[tuple[int, int, str, str]] = []

    report = {
        "tables": 0,
        "constants": 0,
        "oob": [],
        "overlaps": [],
        "axis_z_overlaps": [],
        "shared_axis_refs": 0,
        "misaligned": [],
        "dup_symbols": [],
        "hdr_mismatches": [],
        "non_monotonic": [],
        "const_axes": [],
        "sci_equations": [],
        "bad_equations": [],
        "bad_categories": 0,
        "unused_categories": 0,
        "dup_uids": 0,
        "schema_issues": schema_issues,
    }

    for t in root.findall(".//XDFTABLE"):
        report["tables"] += 1
        uid = t.get("uniqueid")
        if uid in seen_uids:
            report["dup_uids"] += 1
        seen_uids.add(uid)

        ttl = (t.findtext("title") or "").strip()
        desc = (t.findtext("description") or "").strip()
        bm = re.search(r"Bosch A2L(?: scalar)?:\s*([^,)]+)", desc)
        tm = re.search(r"\[([A-Za-z][A-Za-z0-9_\.]*)\]", ttl)
        sym = bm.group(1).strip() if bm else (tm.group(1).strip() if tm else None)
        if sym:
            if sym in seen_bosch:
                report["dup_symbols"].append((sym, ttl))
            seen_bosch.add(sym)

        cm = t.find("CATEGORYMEM")
        if cm is None or cm.get("category") not in valid_cats:
            report["bad_categories"] += 1
        else:
            used_cats.add(cm.get("category"))

        ax_map = {}
        for ax in t.findall("XDFAXIS"):
            aid = ax.get("id")
            ed = ax.find("EMBEDDEDDATA")
            m_el = ax.find("MATH")
            eq = (m_el.get("equation") if m_el is not None else "X") or "X"
            if re.search(r"\d[eE][+-]?\d", eq):
                report["sci_equations"].append((ttl, aid, eq))
            try:
                safe_eval_eq(eq, 100.0)
            except Exception as exc:
                report["bad_equations"].append((ttl, aid, eq, str(exc)))

            ei = ax.find("embedinfo")
            if ed is None or not ed.get("mmedaddress"):
                if aid in ("x", "y") and ei is not None and ei.get("type") == "1":
                    report["schema_issues"].append(f"{ttl} [{aid}]: <embedinfo type='1'/> on label-only axis (no mmedaddress)")
            if ed is not None and ed.get("mmedaddress"):
                bits_s = ed.get("mmedelementsizebits") or "16"
                tflags_s = ed.get("mmedtypeflags")
                if tflags_s is None:
                    report["schema_issues"].append(f"{ttl} [{aid}]: missing mmedtypeflags on ROM-embedded data")
                elif int(bits_s) >= 16 and not (int(tflags_s, 16) & 2):
                    report["schema_issues"].append(f"{ttl} [{aid}]: Big-Endian flags {tflags_s} on {bits_s}-bit TC1796 data")
                if aid in ("x", "y") and ed.get("mmedmajorstridebits") != bits_s:
                    report["schema_issues"].append(f"{ttl} [{aid}]: ROM axis mmedmajorstridebits={ed.get('mmedmajorstridebits')} != {bits_s}")
                addr = int(ed.get("mmedaddress"), 16)
                cols = int(ed.get("mmedcolcount") or 1)
                rows = int(ed.get("mmedrowcount") or 1)
                bits = int(ed.get("mmedelementsizebits") or 16)
                flags = int(ed.get("mmedtypeflags") or "0x02", 16)
                signed = bool(flags & 1)
                elem_sz = max(1, bits // 8)
                n_bytes = cols * rows * elem_sz
                if elem_sz >= 2 and (addr % elem_sz) != 0:
                    report["misaligned"].append((ttl, aid, hex(addr), bits))
                ax_map[aid] = {
                    "addr": addr, "cols": cols, "rows": rows,
                    "bits": bits, "signed": signed, "n_bytes": n_bytes,
                }
                if not (cal_start <= addr and addr + n_bytes <= cal_end):
                    report["oob"].append((ttl, aid, hex(addr)))
                elif aid in ("x", "y"):
                    axis_spans.append((addr, n_bytes, ttl, aid))
                    cnt = cols if cols > 1 else rows
                    if cnt > 1:
                        vals = _read_vals(data, addr, cnt, bits, signed)
                        if len(set(vals)) == 1:
                            report["const_axes"].append((ttl, aid, vals[:4]))
                        elif not (
                            all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1))
                            or all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))
                        ):
                            report["non_monotonic"].append((ttl, aid, vals[:8]))

        is_shared_axis_tbl = "{shared axis}" in ttl
        z = ax_map.get("z")
        if z:
            za, zn = z["addr"], z["n_bytes"]
            if 0 <= za and za + zn <= len(z_occ):
                if any(z_occ[za:za + zn]):
                    report["overlaps"].append((ttl, hex(za), zn))
                z_occ[za:za + zn] = b"\x01" * zn
                if not is_shared_axis_tbl:
                    z_non_axis_occ[za:za + zn] = b"\x01" * zn

            # Check Bosch inline dimension headers when axes sit immediately ahead of Z
            x = ax_map.get("x")
            y = ax_map.get("y")
            if x and y and y["addr"] + y["n_bytes"] == x["addr"] and x["addr"] + x["n_bytes"] == za:
                ya = y["addr"]
                h16 = struct.unpack_from("<HH", data, ya - 4) if ya >= 4 else None
                h8 = struct.unpack_from("<BB", data, ya - 2) if ya >= 2 else None
                exp = (z["rows"], z["cols"])
                if h16 != exp and h8 != exp:
                    report["hdr_mismatches"].append((ttl, hex(ya), exp, h16, h8))
            elif x and not y and z["rows"] == 1 and x["addr"] + x["n_bytes"] == za:
                xa = x["addr"]
                h16 = struct.unpack_from("<H", data, xa - 2)[0] if xa >= 2 else None
                h8_res = struct.unpack_from("<BB", data, xa - 2) if xa >= 2 else None
                h8_raw = struct.unpack_from("<B", data, xa - 1)[0] if xa >= 1 else None
                ok_hdr = (
                    h16 == z["cols"]
                    or (h8_res is not None and (xa % 2 == 0) and h8_res[0] == z["cols"] and h8_res[1] in (0, z["cols"], 0xFF))
                    or (x["bits"] == 8 and h8_raw == z["cols"])
                )
                if not ok_hdr:
                    report["hdr_mismatches"].append((ttl, hex(xa), z["cols"], h16, h8_res))

    for c in root.findall(".//XDFCONSTANT"):
        report["constants"] += 1
        uid = c.get("uniqueid")
        if uid in seen_uids:
            report["dup_uids"] += 1
        seen_uids.add(uid)

        ttl = (c.findtext("title") or "").strip()
        desc = (c.findtext("description") or "").strip()
        bm = re.search(r"Bosch A2L(?: scalar)?:\s*([^,)]+)", desc)
        tm = re.search(r"\[([A-Za-z][A-Za-z0-9_\.]*)\]", ttl)
        sym = bm.group(1).strip() if bm else (tm.group(1).strip() if tm else None)
        if sym:
            if sym in seen_bosch:
                report["dup_symbols"].append((sym, ttl))
            seen_bosch.add(sym)

        cm = c.find("CATEGORYMEM")
        if cm is None or cm.get("category") not in valid_cats:
            report["bad_categories"] += 1
        else:
            used_cats.add(cm.get("category"))
        m_el = c.find("MATH")
        eq = (m_el.get("equation") if m_el is not None else "X") or "X"
        if re.search(r"\d[eE][+-]?\d", eq):
            report["sci_equations"].append((ttl, "const", eq))
        try:
            safe_eval_eq(eq, 100.0)
        except Exception as exc:
            report["bad_equations"].append((ttl, "const", eq, str(exc)))

        ed = c.find("EMBEDDEDDATA")
        if ed is not None and ed.get("mmedaddress"):
            tflags_s = ed.get("mmedtypeflags")
            bits_s = ed.get("mmedelementsizebits") or "16"
            if tflags_s is None:
                report["schema_issues"].append(f"{ttl} [const]: missing mmedtypeflags")
            elif int(bits_s) >= 16 and not (int(tflags_s, 16) & 2):
                report["schema_issues"].append(f"{ttl} [const]: Big-Endian flags {tflags_s} on {bits_s}-bit TC1796 constant")
            addr = int(ed.get("mmedaddress"), 16)
            bits = int(ed.get("mmedelementsizebits") or 16)
            n_bytes = max(1, bits // 8)
            if n_bytes >= 2 and (addr % n_bytes) != 0:
                report["misaligned"].append((ttl, "const", hex(addr), bits))
            if not (cal_start <= addr and addr + n_bytes <= cal_end):
                report["oob"].append((ttl, "const", hex(addr)))
            else:
                if any(z_occ[addr:addr + n_bytes]):
                    report["overlaps"].append((ttl, hex(addr), n_bytes))
                z_occ[addr:addr + n_bytes] = b"\x01" * n_bytes
                z_non_axis_occ[addr:addr + n_bytes] = b"\x01" * n_bytes

    # Check that NO axis span overlaps ANY non-AXIS_PTS table Z-data or constant!
    for a, n_bytes, ttl, aid in axis_spans:
        if any(z_non_axis_occ[a:a + n_bytes]):
            report["axis_z_overlaps"].append((ttl, aid, hex(a), n_bytes))
        elif any(z_occ[a:a + n_bytes]):
            report["shared_axis_refs"] += 1

    report["unused_categories"] = len(set(valid_cats.keys()) - used_cats)

    fail_count = (
        len(report["oob"])
        + len(report["overlaps"])
        + len(report["axis_z_overlaps"])
        + len(report["misaligned"])
        + len(report["dup_symbols"])
        + len(report["hdr_mismatches"])
        + len(report["non_monotonic"])
        + len(report["const_axes"])
        + len(report["sci_equations"])
        + len(report["bad_equations"])
        + report["bad_categories"]
        + report["unused_categories"]
        + report["dup_uids"]
        + len(report["schema_issues"])
    )
    report["fail_count"] = fail_count
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate a TunerPro XDF against a 2 MB EDC17CP09 flash binary.")
    ap.add_argument("xdf", type=Path, help="Path to TunerPro .xdf file")
    ap.add_argument("binary", type=Path, help="Path to 2 MB internal flash .bin/.mpc file")
    ap.add_argument("--cal-start", type=lambda x: int(x, 0), default=0x180000, help="Calibration region start (default: 0x180000)")
    ap.add_argument("--cal-end", type=lambda x: int(x, 0), default=0x1FE900, help="Calibration region end (default: 0x1FE900)")
    args = ap.parse_args()

    r = validate_xdf(args.xdf, args.binary, cal_start=args.cal_start, cal_end=args.cal_end)
    status = "PASS (0 errors)" if r["fail_count"] == 0 else f"FAIL ({r['fail_count']} issues)"
    print(
        f"Validated {args.xdf.name} against {args.binary.name}:\n"
        f"  Tables: {r['tables']}, Constants: {r['constants']} (SharedAxisRefs={r['shared_axis_refs']})\n"
        f"  OOB={len(r['oob'])} Overlaps={len(r['overlaps'])} AxisZOvlp={len(r['axis_z_overlaps'])} "
        f"Misaligned={len(r['misaligned'])} DupSym={len(r['dup_symbols'])} HdrMismatch={len(r['hdr_mismatches'])} "
        f"NonMono={len(r['non_monotonic'])} ConstAxis={len(r['const_axes'])} SciEq={len(r['sci_equations'])} "
        f"BadEq={len(r['bad_equations'])} BadCat={r['bad_categories']} UnusedCat={r['unused_categories']} DupUID={r['dup_uids']} Schema={len(r['schema_issues'])}\n"
        f"  RESULT: {status}"
    )
    if r["fail_count"] > 0:
        for key in ("oob", "overlaps", "axis_z_overlaps", "misaligned", "dup_symbols", "hdr_mismatches", "non_monotonic", "const_axes", "sci_equations", "bad_equations", "schema_issues"):
            if r[key]:
                print(f"  Sample {key}: {r[key][:5]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
