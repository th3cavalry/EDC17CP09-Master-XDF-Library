#!/usr/bin/env python3
"""TunerPro XDF XML builders for Bosch EDC17 inline maps, shared-axis maps, and scalar constants."""
from __future__ import annotations
import json
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_TR_PATH = Path(__file__).with_name("a2l_translations_en.json")

BOSCH_CAT_MAP = {
    "AccPed": "Engine torque request",
    "APP": "Accelerator pedal",
    "Brk": "Brake switch / plausibility",
    "BrkP": "Brake pressure",
    "Com": "CAN communication",
    "AirCtl": "Air control",
    "AFS": "Air control",
    "Air": "Air control",
    "ASMod": "Air / Exhaust model",
    "ASDrf": "Air / Exhaust model",
    "CEngDsT": "Engine thermal / cooling",
    "CoEng": "Engine coordination / start-stop",
    "CoEOM": "Operating mode (EOM)",
    "CoVeh": "Vehicle coordination",
    "Conv": "Transmission / converter",
    "DFES": "DTC / Diagnostics",
    "DSM": "DTC / Diagnostics",
    "EGR": "EGR system",
    "EngPrt": "Engine protection / limiters",
    "EngM": "Engine torque limiters",
    "FlSys": "Fuel system",
    "Glw": "Glow plug system",
    "HLSDem": "Idle speed",
    "InjCrv": "Injection system",
    "InjCtl": "Injection system",
    "InjVlv": "Injection system",
    "MeUn": "Rail pressure",
    "MoF": "Torque monitoring",
    "MoC": "Torque monitoring",
    "PCR": "Boost pressure control",
    "PFlt": "DPF / Particulate filter",
    "Rail": "Rail pressure",
    "RailP": "Rail pressure",
    "SCR": "SCR / AdBlue",
    "Smk": "Smoke limitation",
    "T15": "Startup / Ignition",
    "Tra": "Gearbox torque limiter",
    "Trq": "Engine torque limiters",
    "VehV": "Vehicle speed / cruise",
    "ACCtl": "A/C & accessories",
}


def load_translations(path: Path | None = None) -> dict:
    p = path or DEFAULT_TR_PATH
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def flags_for(signed: bool) -> str:
    return "0x03" if signed else "0x02"  # bit0=signed, bit1=lsbfirst


def bosch_category(name: str, fn: str = "") -> str:
    prefix = name.split("_")[0]
    if prefix in BOSCH_CAT_MAP:
        return BOSCH_CAT_MAP[prefix]
    for k, v in BOSCH_CAT_MAP.items():
        if prefix.startswith(k):
            return v
    return f"Bosch A2L ({prefix})"


def _append_axis(parent: ET.Element, axis_id: str, addr: int, cnt: int, bits: int, signed: bool, cm: dict | None) -> None:
    cm = cm or {}
    ax = ET.SubElement(parent, "XDFAXIS", id=axis_id, uniqueid="0x0")
    ET.SubElement(
        ax, "EMBEDDEDDATA",
        mmedtypeflags=flags_for(signed),
        mmedaddress=f"0x{addr:X}",
        mmedelementsizebits=str(bits),
        mmedcolcount=str(cnt),
        mmedmajorstridebits="0",
        mmedminorstridebits="0",
    )
    ET.SubElement(ax, "units").text = cm.get("unit", "")
    ET.SubElement(ax, "indexcount").text = str(cnt)
    ET.SubElement(ax, "decimalpl").text = str(cm.get("dec", 2))
    ET.SubElement(ax, "embedinfo", type="1")
    ET.SubElement(ax, "datatype").text = "0"
    ET.SubElement(ax, "unittype").text = "0"
    ET.SubElement(ax, "DALINK", index="0")
    m = ET.SubElement(ax, "MATH", equation=cm.get("eq", "X"))
    ET.SubElement(m, "VAR", id="X")


def _append_dummy_y_axis(parent: ET.Element) -> None:
    ax_y = ET.SubElement(parent, "XDFAXIS", id="y", uniqueid="0x0")
    ET.SubElement(ax_y, "indexcount").text = "1"
    ET.SubElement(ax_y, "embedinfo", type="1")
    ET.SubElement(ax_y, "datatype").text = "0"
    ET.SubElement(ax_y, "unittype").text = "0"
    ET.SubElement(ax_y, "DALINK", index="0")
    ET.SubElement(ax_y, "LABEL", index="0", value="0.00")
    my = ET.SubElement(ax_y, "MATH", equation="X")
    ET.SubElement(my, "VAR", id="X")


def make_inline_xdftable(uid: int, cat_idx: int, item: dict, tr_map: dict) -> ET.Element:
    """Create a TunerPro XDFTABLE for a matched inline Bosch A2L map or curve."""
    t = ET.Element("XDFTABLE", uniqueid=f"0x{uid:X}", flags="0x0")
    off = item["tgt_off"]
    z_addr = off + item["z_rel"]
    dims = f"{item['ny']}x{item['nx']}" if item["type"] == "MAP" else f"{item['nx']}x1"
    tr = tr_map.get(item["name"])
    title_el = ET.SubElement(t, "title")
    if tr and tr.get("title"):
        title_el.text = f"{tr['title']} [{item['name']}] ({dims}) [0x{z_addr:X}]"
    else:
        title_el.text = f"{item['name']} ({dims}) [0x{z_addr:X}]"
    ET.SubElement(t, "CATEGORYMEM", index="0", category=str(cat_idx))

    if item["type"] == "MAP":
        # Bosch COLUMN_DIR: A2L 2nd axis (y_rel, ny) -> TunerPro X (cols); A2L 1st axis (x_rel, nx) -> TunerPro Y (rows)
        _append_axis(t, "x", off + item["y_rel"], item["ny"], item["y_bits"], item["y_signed"], item.get("y_cm"))
        _append_axis(t, "y", off + item["x_rel"], item["nx"], item["x_bits"], item["x_signed"], item.get("x_cm"))
        z_rows, z_cols = item["nx"], item["ny"]
    else:
        _append_axis(t, "x", off + item["x_rel"], item["nx"], item["x_bits"], item["x_signed"], item.get("x_cm"))
        _append_dummy_y_axis(t)
        z_rows, z_cols = 1, item["nx"]

    z_cm = item.get("z_cm") or {}
    ax_z = ET.SubElement(t, "XDFAXIS", id="z")
    ET.SubElement(
        ax_z, "EMBEDDEDDATA",
        mmedtypeflags=flags_for(item["z_signed"]),
        mmedaddress=f"0x{z_addr:X}",
        mmedelementsizebits=str(item["z_bits"]),
        mmedrowcount=str(z_rows),
        mmedcolcount=str(z_cols),
        mmedmajorstridebits="0",
        mmedminorstridebits="0",
    )
    ET.SubElement(ax_z, "units").text = z_cm.get("unit", "")
    ET.SubElement(ax_z, "decimalpl").text = str(z_cm.get("dec", 2))
    ET.SubElement(ax_z, "outputtype").text = "1"
    mz = ET.SubElement(ax_z, "MATH", equation=z_cm.get("eq", "X"))
    ET.SubElement(mz, "VAR", id="X")

    desc_parts = []
    if tr and tr.get("desc"):
        desc_parts.append(tr["desc"])
    elif item.get("desc"):
        desc_parts.append(item["desc"])
    ax_desc = f"Axes: {item.get('x_input', '')}" + (f" x {item.get('y_input', '')}" if item["type"] == "MAP" else "")
    desc_parts.append(f"(Bosch A2L: {item['name']}, module {item.get('fn', '')}, {ax_desc}).")
    ET.SubElement(t, "description").text = " ".join(desc_parts)
    return t


def make_shared_xdftable(uid: int, cat_idx: int, item: dict, tr_map: dict) -> ET.Element:
    """Create a TunerPro XDFTABLE for a matched shared-axis (COM_AXIS / MapG / CurG) map or curve."""
    t = ET.Element("XDFTABLE", uniqueid=f"0x{uid:X}", flags="0x0")
    z_addr = item["tgt_z"]
    dims = f"{item['ny']}x{item['nx']}" if item["type"] == "MAP" else f"{item['nx']}x1"
    tr = tr_map.get(item["name"])
    title_el = ET.SubElement(t, "title")
    if tr and tr.get("title"):
        title_el.text = f"{tr['title']} [{item['name']}] ({dims}) [0x{z_addr:X}]"
    else:
        title_el.text = f"{item['name']} ({dims}) [0x{z_addr:X}]"
    ET.SubElement(t, "CATEGORYMEM", index="0", category=str(cat_idx))

    ax0 = item["ax0"]
    if item["type"] == "MAP":
        ax1 = item["ax1"]
        _append_axis(t, "x", item["ax1_pts_addr"], item["ny"], ax1["bits"], ax1["signed"], ax1.get("cm"))
        _append_axis(t, "y", item["ax0_pts_addr"], item["nx"], ax0["bits"], ax0["signed"], ax0.get("cm"))
        z_rows, z_cols = item["nx"], item["ny"]
    else:
        _append_axis(t, "x", item["ax0_pts_addr"], item["nx"], ax0["bits"], ax0["signed"], ax0.get("cm"))
        _append_dummy_y_axis(t)
        z_rows, z_cols = 1, item["nx"]

    z_cm = item.get("z_cm") or {}
    ax_z = ET.SubElement(t, "XDFAXIS", id="z")
    ET.SubElement(
        ax_z, "EMBEDDEDDATA",
        mmedtypeflags=flags_for(item["z_signed"]),
        mmedaddress=f"0x{z_addr:X}",
        mmedelementsizebits=str(item["z_bits"]),
        mmedrowcount=str(z_rows),
        mmedcolcount=str(z_cols),
        mmedmajorstridebits="0",
        mmedminorstridebits="0",
    )
    ET.SubElement(ax_z, "units").text = z_cm.get("unit", "")
    ET.SubElement(ax_z, "decimalpl").text = str(z_cm.get("dec", 2))
    ET.SubElement(ax_z, "outputtype").text = "1"
    mz = ET.SubElement(ax_z, "MATH", equation=z_cm.get("eq", "X"))
    ET.SubElement(mz, "VAR", id="X")

    desc_parts = []
    if tr and tr.get("desc"):
        desc_parts.append(tr["desc"])
    elif item.get("desc"):
        desc_parts.append(item["desc"])
    ax_desc = f"Shared axes: {item.get('x_input', '')}" + (f" x {item.get('y_input', '')}" if item["type"] == "MAP" else "")
    desc_parts.append(f"(Bosch A2L: {item['name']}, module {item.get('fn', '')}, {ax_desc}).")
    ET.SubElement(t, "description").text = " ".join(desc_parts)
    return t


def make_scalar_xdfconstant(uid: int, cat_idx: int, sc: dict, tr_map: dict) -> ET.Element:
    """Create a TunerPro XDFCONSTANT for a matched Bosch A2L VALUE scalar."""
    addr = sc["tgt_addr"]
    tr = tr_map.get(sc["name"])
    c = ET.Element("XDFCONSTANT", uniqueid=f"0x{uid:X}")
    title_el = ET.SubElement(c, "title")
    if tr and tr.get("title"):
        title_el.text = f"{tr['title']} [{sc['name']}] [0x{addr:X}]"
    else:
        title_el.text = f"{sc['name']} [0x{addr:X}]"
    ET.SubElement(c, "CATEGORYMEM", index="0", category=str(cat_idx))
    ET.SubElement(
        c, "EMBEDDEDDATA",
        mmedtypeflags=flags_for(sc["signed"]),
        mmedaddress=f"0x{addr:X}",
        mmedelementsizebits=str(sc["bits"]),
        mmedmajorstridebits="0",
        mmedminorstridebits="0",
    )
    cm = sc.get("cm") or {}
    ET.SubElement(c, "units").text = cm.get("unit", "")
    ET.SubElement(c, "decimalpl").text = str(cm.get("dec", 2))
    ET.SubElement(c, "outputtype").text = "1"
    m = ET.SubElement(c, "MATH", equation=cm.get("eq", "X"))
    ET.SubElement(m, "VAR", id="X")

    desc_parts = []
    if tr and tr.get("desc"):
        desc_parts.append(tr["desc"])
    elif sc.get("desc"):
        desc_parts.append(sc["desc"])
    desc_parts.append(f"(Bosch A2L scalar: {sc['name']}, module {sc.get('fn', '')}).")
    ET.SubElement(c, "description").text = " ".join(desc_parts)
    return c
