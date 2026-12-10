#!/usr/bin/env python3
"""Standalone validator for TunerPro XDF definitions against a 2 MB Bosch EDC17CP09 internal flash binary."""
from __future__ import annotations
import argparse
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _read_vals(data: bytes, addr: int, n: int, bits: int, signed: bool) -> list[int]:
    fmt = {8: ("b" if signed else "B"), 16: ("h" if signed else "H"), 32: ("i" if signed else "I")}[bits]
    return list(struct.unpack_from("<" + fmt * n, data, addr))


def _eval_eq(eq: str, x: float) -> float:
    return float(eval(eq, {"__builtins__": {}}, {"X": float(x)}))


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

    root = ET.parse(xdf_path).getroot()
    hdr = root.find("XDFHEADER")
    if hdr is None:
        raise ValueError("Missing XDFHEADER element in XDF.")

    valid_cats = {str(int(c.get("index"), 16) + 1) for c in hdr.findall("CATEGORY")}
    seen_uids: set[str] = set()
    occ = bytearray(len(data))

    report = {
        "tables": 0,
        "constants": 0,
        "oob": [],
        "overlaps": [],
        "hdr_mismatches": [],
        "non_monotonic": [],
        "sci_equations": [],
        "bad_equations": [],
        "bad_categories": 0,
        "dup_uids": 0,
    }

    for t in root.findall(".//XDFTABLE"):
        report["tables"] += 1
        uid = t.get("uniqueid")
        if uid in seen_uids:
            report["dup_uids"] += 1
        seen_uids.add(uid)

        ttl = (t.findtext("title") or "").strip()
        cm = t.find("CATEGORYMEM")
        if cm is None or cm.get("category") not in valid_cats:
            report["bad_categories"] += 1

        ax_map = {}
        for ax in t.findall("XDFAXIS"):
            aid = ax.get("id")
            ed = ax.find("EMBEDDEDDATA")
            m_el = ax.find("MATH")
            eq = (m_el.get("equation") if m_el is not None else "X") or "X"
            if re.search(r"\d[eE][+-]?\d", eq):
                report["sci_equations"].append((ttl, aid, eq))
            try:
                _eval_eq(eq, 100.0)
            except Exception as exc:
                report["bad_equations"].append((ttl, aid, eq, str(exc)))

            if ed is not None and ed.get("mmedaddress"):
                addr = int(ed.get("mmedaddress"), 16)
                cols = int(ed.get("mmedcolcount") or 1)
                rows = int(ed.get("mmedrowcount") or 1)
                bits = int(ed.get("mmedelementsizebits") or 16)
                flags = int(ed.get("mmedtypeflags") or "0x02", 16)
                signed = bool(flags & 1)
                n_bytes = cols * rows * max(1, bits // 8)
                ax_map[aid] = {
                    "addr": addr, "cols": cols, "rows": rows,
                    "bits": bits, "signed": signed, "n_bytes": n_bytes,
                }
                if not (cal_start <= addr and addr + n_bytes <= cal_end):
                    report["oob"].append((ttl, aid, hex(addr)))
                elif aid in ("x", "y"):
                    cnt = cols if cols > 1 else rows
                    if cnt > 1:
                        vals = _read_vals(data, addr, cnt, bits, signed)
                        if not (all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)) or all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))):
                            report["non_monotonic"].append((ttl, aid, vals[:8]))

        z = ax_map.get("z")
        if z:
            za, zn = z["addr"], z["n_bytes"]
            if 0 <= za and za + zn <= len(occ):
                if any(occ[za:za + zn]):
                    report["overlaps"].append((ttl, hex(za), zn))
                occ[za:za + zn] = b"\x01" * zn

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
                h8 = struct.unpack_from("<B", data, xa - 1)[0] if xa >= 1 else None
                if h16 != z["cols"] and h8 != z["cols"]:
                    report["hdr_mismatches"].append((ttl, hex(xa), z["cols"], h16, h8))

    for c in root.findall(".//XDFCONSTANT"):
        report["constants"] += 1
        uid = c.get("uniqueid")
        if uid in seen_uids:
            report["dup_uids"] += 1
        seen_uids.add(uid)

        ttl = (c.findtext("title") or "").strip()
        cm = c.find("CATEGORYMEM")
        if cm is None or cm.get("category") not in valid_cats:
            report["bad_categories"] += 1
        m_el = c.find("MATH")
        eq = (m_el.get("equation") if m_el is not None else "X") or "X"
        if re.search(r"\d[eE][+-]?\d", eq):
            report["sci_equations"].append((ttl, "const", eq))
        try:
            _eval_eq(eq, 100.0)
        except Exception as exc:
            report["bad_equations"].append((ttl, "const", eq, str(exc)))

        ed = c.find("EMBEDDEDDATA")
        if ed is not None and ed.get("mmedaddress"):
            addr = int(ed.get("mmedaddress"), 16)
            bits = int(ed.get("mmedelementsizebits") or 16)
            n_bytes = max(1, bits // 8)
            if not (cal_start <= addr and addr + n_bytes <= cal_end):
                report["oob"].append((ttl, "const", hex(addr)))
            else:
                if any(occ[addr:addr + n_bytes]):
                    report["overlaps"].append((ttl, hex(addr), n_bytes))
                occ[addr:addr + n_bytes] = b"\x01" * n_bytes

    fail_count = (
        len(report["oob"])
        + len(report["overlaps"])
        + len(report["hdr_mismatches"])
        + len(report["non_monotonic"])
        + len(report["sci_equations"])
        + len(report["bad_equations"])
        + report["bad_categories"]
        + report["dup_uids"]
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
    print(
        f"Validated {args.xdf.name} against {args.binary.name}:\n"
        f"  Tables: {r['tables']}, Constants: {r['constants']}\n"
        f"  OOB={len(r['oob'])} Overlaps={len(r['overlaps'])} HdrMismatch={len(r['hdr_mismatches'])} "
        f"NonMono={len(r['non_monotonic'])} SciEq={len(r['sci_equations'])} BadEq={len(r['bad_equations'])} "
        f"BadCat={r['bad_categories']} DupUID={r['dup_uids']}\n"
        + "  RESULT: " + ("PASS (0 errors)" if r["fail_count"] == 0 else f"FAIL ({r['fail_count']} issues)")
    )
    if r["fail_count"] > 0:
        for key in ("oob", "overlaps", "hdr_mismatches", "non_monotonic", "sci_equations", "bad_equations"):
            if r[key]:
                print(f"  Sample {key}: {r[key][:5]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
