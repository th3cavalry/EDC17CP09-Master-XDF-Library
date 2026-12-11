#!/usr/bin/env python3
"""Generic Bosch ASAP2 (.a2l) + Intel HEX (.hex) parser for EDC17CP09 calibration matching.

Supports reading directly from either:
  - A paired .a2l file and .hex (or raw 2 MB .bin) file, or
  - A .zip archive containing one .a2l file and one .hex/.bin file.
"""
from __future__ import annotations
import re
import struct
import zipfile
from pathlib import Path

KEY_SCALAR_MODULES = {
    "AccPed", "APP", "AirCtl", "AFS", "Brk", "BrkP", "CoEng", "Com", "CoTemp", "CoVeh", "Conv", "EngPrt", "EngM",
    "Glw", "HLSDem", "InjCrv", "InjCtl", "InjVlv", "PCR", "PFlt", "Rail",
    "RailP", "SCR", "SmkLim", "TCPrt", "Tra", "VehV",
}


def load_hex_bytes(raw_hex: bytes, base_addr: int = 0x80000000, flash_size: int = 0x200000) -> bytes:
    """Decode an Intel HEX image (or pass through a 2 MB / 4 MB raw binary) into a flat 2 MB buffer."""
    if not raw_hex.lstrip().startswith(b":"):
        if len(raw_hex) == flash_size:
            return raw_hex
        if len(raw_hex) == flash_size * 2:
            return raw_hex[:flash_size]
        raise ValueError(f"Expected Intel HEX or 2 MB / 4 MB raw binary, got {len(raw_hex):,} bytes.")
    buf = bytearray(b"\xff" * flash_size)
    ulba = 0
    usba = 0
    for lineno, line in enumerate(raw_hex.splitlines(), 1):
        s = line.decode("latin1", errors="ignore").strip()
        if not s:
            continue
        if not s.startswith(":"):
            continue
        try:
            b = bytes.fromhex(s[1:])
        except ValueError as exc:
            raise ValueError(f"Malformed Intel HEX record at line {lineno}") from exc
        if len(b) < 5 or (sum(b) & 0xFF) != 0:
            raise ValueError(f"Intel HEX checksum mismatch at line {lineno}")
        n, off, t = b[0], (b[1] << 8) | b[2], b[3]
        d = b[4:4 + n]
        if t == 1:
            break
        if t == 4 and len(d) >= 2:
            ulba = ((d[0] << 8) | d[1]) << 16
        elif t == 2 and len(d) >= 2:
            usba = ((d[0] << 8) | d[1]) << 4
        elif t == 0 and n > 0:
            a = ulba + usba + off - base_addr
            if 0 <= a and a + n <= flash_size:
                buf[a:a + n] = d
    return bytes(buf)


def load_a2l_and_hex(
    a2l_path: Path | None = None,
    hex_path: Path | None = None,
    zip_path: Path | None = None,
    base_addr: int = 0x80000000,
) -> tuple[str, bytes, dict]:
    """Load A2L text and 2 MB reference binary from either separate files or a zip archive."""
    meta = {}
    if zip_path is not None:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = [n for n in zf.namelist() if not n.endswith("/") and not Path(n).name.startswith("._")]
            a2l_names = [n for n in names if n.lower().endswith(".a2l")]
            hex_names = [n for n in names if n.lower().endswith((".hex", ".bin", ".mpc"))]
            if not a2l_names or not hex_names:
                raise ValueError(f"Zip archive must contain one .a2l and one .hex/.bin file: {zip_path}")
            a2l_text = zf.read(a2l_names[0]).decode("latin1")
            ref_bin = load_hex_bytes(zf.read(hex_names[0]), base_addr=base_addr)
            meta["a2l_name"] = Path(a2l_names[0]).name
            meta["hex_name"] = Path(hex_names[0]).name
            meta["source"] = str(zip_path.name)
    else:
        if a2l_path is None or hex_path is None:
            raise ValueError("Provide either zip_path or both a2l_path and hex_path.")
        a2l_text = a2l_path.read_text(encoding="latin1")
        ref_bin = load_hex_bytes(hex_path.read_bytes(), base_addr=base_addr)
        meta["a2l_name"] = a2l_path.name
        meta["hex_name"] = hex_path.name
        meta["source"] = a2l_path.name

    m_epk = re.search(r'EPK\s+"([^"]+)"', a2l_text)
    if m_epk:
        meta["epk"] = m_epk.group(1)
    return a2l_text, ref_bin, meta


def _fmt_dec(v: float) -> str:
    s = f"{v:.12f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def parse_compu_methods(text: str) -> dict:
    methods = {}
    for m in re.finditer(
        r'/begin COMPU_METHOD\s+(\S+)\s+"([^"]*)"\s+(\S+)\s+"([^"]*)"\s+"([^"]*)"(.*?)/end COMPU_METHOD',
        text,
        re.S,
    ):
        name, _desc, conv_type, fmt, unit, body = m.groups()
        dec = 2
        fm = re.search(r"\.(\d+)", fmt)
        if fm:
            dec = min(int(fm.group(1)), 4)
        eq = "X"
        scale = 1.0
        offset = 0.0
        if conv_type == "RAT_FUNC":
            cm = re.search(
                r"COEFFS\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)",
                body,
            )
            if cm:
                a, b, c, d, e, f = [float(x) for x in cm.groups()]
                if a == 0 and d == 0 and e == 0 and b != 0:
                    scale = f / b
                    offset = -c / b
                    if abs(scale - 1.0) < 1e-12 and abs(offset) < 1e-12:
                        eq = "X"
                    elif abs(offset) < 1e-12:
                        eq = f"X*{_fmt_dec(scale)}"
                    else:
                        sign = "+" if offset >= 0 else "-"
                        if abs(scale - 1.0) < 1e-12:
                            eq = f"X{sign}{_fmt_dec(abs(offset))}"
                        else:
                            eq = f"X*{_fmt_dec(scale)}{sign}{_fmt_dec(abs(offset))}"
        methods[name] = {
            "unit": unit,
            "dec": dec,
            "eq": eq,
            "scale": scale,
            "offset": offset,
        }
    return methods


def parse_record_layouts(text: str) -> dict:
    rls = {}
    type_map = {
        "BYTE": (8, False), "UBYTE": (8, False), "SBYTE": (8, True),
        "WORD": (16, False), "UWORD": (16, False), "SWORD": (16, True),
        "LONG": (32, False), "ULONG": (32, False), "SLONG": (32, True),
        "FLOAT32_IEEE": (32, True),
    }
    for m in re.finditer(r"/begin RECORD_LAYOUT\s+(\S+)(.*?)/end RECORD_LAYOUT", text, re.S):
        name, body = m.groups()
        fields = {}
        for key in ("NO_AXIS_PTS_X", "NO_AXIS_PTS_Y", "AXIS_PTS_X", "AXIS_PTS_Y", "FNC_VALUES"):
            fm = re.search(rf"\b{key}\s+(\d+)\s+(\w+)", body)
            if fm:
                pos = int(fm.group(1))
                dt = fm.group(2)
                if dt not in type_map:
                    continue
                bits, signed = type_map[dt]
                fields[key] = {"pos": pos, "dtype": dt, "bits": bits, "signed": signed}
        for ri, rm in enumerate(re.finditer(r"\bRESERVED\s+(\d+)\s+(\w+)", body)):
            rpos = int(rm.group(1))
            rdt = rm.group(2)
            rbits, rsigned = type_map.get(rdt, (8, False))
            fields[f"RESERVED_{ri}"] = {"pos": rpos, "dtype": rdt, "bits": rbits, "signed": rsigned}
        rls[name] = fields
    return rls


def parse_functions(text: str) -> dict[str, str]:
    char_to_fn: dict[str, str] = {}
    for m in re.finditer(r'/begin FUNCTION\s+(\S+)\s+"([^"]*)"(.*?)/end FUNCTION', text, re.S):
        fn_name, _fn_desc, body = m.groups()
        dm = re.search(r"/begin DEF_CHARACTERISTIC(.*?)/end DEF_CHARACTERISTIC", body, re.S)
        if dm:
            for tok in dm.group(1).split():
                char_to_fn.setdefault(tok, fn_name)
    return char_to_fn


def parse_a2l_database(
    a2l_text: str,
    ref_bin: bytes,
    base_addr: int = 0x80000000,
    key_scalar_modules: set[str] | None = None,
) -> tuple[list[dict], dict]:
    """Parse inline maps/curves, AXIS_PTS, shared-axis maps/curves, and key-module VALUE scalars."""
    key_mods = key_scalar_modules if key_scalar_modules is not None else KEY_SCALAR_MODULES
    cms = parse_compu_methods(a2l_text)
    rls = parse_record_layouts(a2l_text)
    fn_map = parse_functions(a2l_text)
    default_cm = {"unit": "", "dec": 2, "eq": "X", "scale": 1.0, "offset": 0.0}

    # 1. Standalone AXIS_PTS
    axis_pts: dict[str, dict] = {}
    for m in re.finditer(
        r'/begin AXIS_PTS\s+(\S+)\s+"([^"]*)"\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+(\S+)\s+\S+\s+(\S+)\s+(\d+)',
        a2l_text,
    ):
        name, desc, ah, inp_qty, rl_name, cm_name, _max_pts = m.groups()
        off = int(ah, 16) - base_addr
        rl = rls.get(rl_name, {})
        if not (0 <= off < len(ref_bin) - 4):
            continue
        no_info = rl.get("NO_AXIS_PTS_X")
        ax_info = rl.get("AXIS_PTS_X")
        if not no_info or not ax_info:
            continue
        nsz = no_info["bits"] // 8
        asz = ax_info["bits"] // 8
        nfmt = {1: "B", 2: "H", 4: "I"}[nsz]
        nx = struct.unpack_from("<" + nfmt, ref_bin, off)[0]
        if not (2 <= nx <= 64):
            continue
        pts_off = off + nsz
        end_off = pts_off + nx * asz
        if end_off > len(ref_bin):
            continue
        axis_pts[name] = {
            "name": name, "desc": desc, "p574_off": off, "pts_rel": nsz,
            "nx": nx, "bits": ax_info["bits"], "signed": ax_info["signed"],
            "input": inp_qty, "cm": cms.get(cm_name, default_cm),
            "hdr_hex": ref_bin[off:end_off].hex(),
            "pts_hex": ref_bin[pts_off:end_off].hex(),
        }

    # 2. Inline and shared-axis MAP / CURVE characteristics
    inline_items: list[dict] = []
    shared_items: list[dict] = []
    for m in re.finditer(
        r'/begin CHARACTERISTIC\s+(\S+)\s+"([^"]*)"\s+(MAP|CURVE)\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+\S+\s+(\S+)\s+[-\d.eE+]+\s+[-\d.eE+]+(.*?)/end CHARACTERISTIC',
        a2l_text,
        re.S,
    ):
        name, desc, typ, ah, rl_name, cm_name, body = m.groups()
        rl = rls.get(rl_name, {})
        if "FNC_VALUES" not in rl:
            continue
        z_rl = rl["FNC_VALUES"]
        if z_rl["dtype"] == "FLOAT32_IEEE":
            continue
        off = int(ah, 16) - base_addr
        if not (0 <= off < len(ref_bin) - 8):
            continue

        ax_descrs = []
        for am in re.finditer(r"/begin AXIS_DESCR\s+(\S+)\s+(\S+)\s+(\S+)\s+(\d+)(.*?)/end AXIS_DESCR", body, re.S):
            ax_attr, inp_qty, ax_cm, max_pts, abody = am.groups()
            ref_m = re.search(r"AXIS_PTS_REF\s+(\S+)", abody)
            ax_descrs.append({
                "attr": ax_attr, "input": inp_qty, "cm": ax_cm,
                "max_pts": int(max_pts), "ref": ref_m.group(1) if ref_m else None,
            })

        z_bits = z_rl["bits"]
        z_signed = z_rl["signed"]

        # Inline 2D MAP
        if typ == "MAP" and all(k in rl for k in ("NO_AXIS_PTS_X", "NO_AXIS_PTS_Y", "AXIS_PTS_X", "AXIS_PTS_Y")):
            seq = sorted(
                [(rl[k]["pos"], k, rl[k]) for k in rl if k in ("NO_AXIS_PTS_X", "NO_AXIS_PTS_Y", "AXIS_PTS_X", "AXIS_PTS_Y", "FNC_VALUES") or k.startswith("RESERVED_")],
                key=lambda x: x[0],
            )
            cur = off
            nx = ny = None
            x_off = y_off = z_off = None
            x_bits, x_signed = rl["AXIS_PTS_X"]["bits"], rl["AXIS_PTS_X"]["signed"]
            y_bits, y_signed = rl["AXIS_PTS_Y"]["bits"], rl["AXIS_PTS_Y"]["signed"]
            valid = True
            for _, k, info in seq:
                sz = info["bits"] // 8
                fmt = {1: "B", 2: "H", 4: "I"}[sz]
                if k.startswith("RESERVED_"):
                    cur += sz
                elif k == "NO_AXIS_PTS_X":
                    nx = struct.unpack_from("<" + fmt, ref_bin, cur)[0]
                    cur += sz
                elif k == "NO_AXIS_PTS_Y":
                    ny = struct.unpack_from("<" + fmt, ref_bin, cur)[0]
                    cur += sz
                elif k == "AXIS_PTS_X":
                    if not nx or not (2 <= nx <= 64):
                        valid = False
                        break
                    x_off = cur
                    cur += nx * sz
                elif k == "AXIS_PTS_Y":
                    if not ny or not (2 <= ny <= 64):
                        valid = False
                        break
                    y_off = cur
                    cur += ny * sz
                elif k == "FNC_VALUES":
                    if not nx or not ny or not (2 <= nx <= 64 and 2 <= ny <= 64):
                        valid = False
                        break
                    z_off = cur
                    cur += nx * ny * sz
            if not valid or cur > len(ref_bin):
                continue
            ax0 = ax_descrs[0] if len(ax_descrs) >= 1 else {"cm": "OneToOne", "input": ""}
            ax1 = ax_descrs[1] if len(ax_descrs) >= 2 else {"cm": "OneToOne", "input": ""}
            inline_items.append({
                "name": name, "desc": desc, "fn": fn_map.get(name, name.split("_")[0]),
                "type": "MAP", "layout": "INLINE", "rl": rl_name, "p574_off": off, "ref_off": off,
                "nx": nx, "ny": ny, "x_rel": x_off - off, "y_rel": y_off - off, "z_rel": z_off - off,
                "hdr_len": z_off - off, "total_len": cur - off,
                "x_bits": x_bits, "x_signed": x_signed, "x_input": ax0["input"], "x_cm": cms.get(ax0["cm"], default_cm),
                "y_bits": y_bits, "y_signed": y_signed, "y_input": ax1["input"], "y_cm": cms.get(ax1["cm"], default_cm),
                "z_bits": z_bits, "z_signed": z_signed, "z_cm": cms.get(cm_name, default_cm),
                "hdr_hex": ref_bin[off:z_off].hex(), "z_hex": ref_bin[z_off:cur].hex(),
            })

        # Inline 1D CURVE
        elif typ == "CURVE" and all(k in rl for k in ("NO_AXIS_PTS_X", "AXIS_PTS_X")):
            seq = sorted(
                [(rl[k]["pos"], k, rl[k]) for k in rl if k in ("NO_AXIS_PTS_X", "AXIS_PTS_X", "FNC_VALUES") or k.startswith("RESERVED_")],
                key=lambda x: x[0],
            )
            cur = off
            nx = None
            x_off = z_off = None
            x_bits, x_signed = rl["AXIS_PTS_X"]["bits"], rl["AXIS_PTS_X"]["signed"]
            valid = True
            for _, k, info in seq:
                sz = info["bits"] // 8
                fmt = {1: "B", 2: "H", 4: "I"}[sz]
                if k.startswith("RESERVED_"):
                    cur += sz
                elif k == "NO_AXIS_PTS_X":
                    nx = struct.unpack_from("<" + fmt, ref_bin, cur)[0]
                    cur += sz
                elif k == "AXIS_PTS_X":
                    if not nx or not (2 <= nx <= 64):
                        valid = False
                        break
                    x_off = cur
                    cur += nx * sz
                elif k == "FNC_VALUES":
                    if not nx or not (2 <= nx <= 64):
                        valid = False
                        break
                    z_off = cur
                    cur += nx * sz
            if not valid or cur > len(ref_bin):
                continue
            ax0 = ax_descrs[0] if len(ax_descrs) >= 1 else {"cm": "OneToOne", "input": ""}
            inline_items.append({
                "name": name, "desc": desc, "fn": fn_map.get(name, name.split("_")[0]),
                "type": "CURVE", "layout": "INLINE", "rl": rl_name, "p574_off": off, "ref_off": off,
                "nx": nx, "ny": 1, "x_rel": x_off - off, "y_rel": None, "z_rel": z_off - off,
                "hdr_len": z_off - off, "total_len": cur - off,
                "x_bits": x_bits, "x_signed": x_signed, "x_input": ax0["input"], "x_cm": cms.get(ax0["cm"], default_cm),
                "y_bits": 16, "y_signed": False, "y_input": "", "y_cm": None,
                "z_bits": z_bits, "z_signed": z_signed, "z_cm": cms.get(cm_name, default_cm),
                "hdr_hex": ref_bin[off:z_off].hex(), "z_hex": ref_bin[z_off:cur].hex(),
            })

        # Shared-axis MAP / CURVE (COM_AXIS referencing AXIS_PTS)
        elif "NO_AXIS_PTS_X" not in rl:
            if typ == "MAP":
                if len(ax_descrs) < 2 or not ax_descrs[0]["ref"] or not ax_descrs[1]["ref"]:
                    continue
                ax0 = axis_pts.get(ax_descrs[0]["ref"])
                ax1 = axis_pts.get(ax_descrs[1]["ref"])
                if not ax0 or not ax1:
                    continue
                nx, ny = ax0["nx"], ax1["nx"]
                z_len = nx * ny * (z_bits // 8)
                if off + z_len > len(ref_bin):
                    continue
                shared_items.append({
                    "name": name, "desc": desc, "fn": fn_map.get(name, name.split("_")[0]),
                    "type": "MAP", "layout": "SHARED", "rl": rl_name, "p574_off": off,
                    "nx": nx, "ny": ny, "x_ref": ax0["name"], "y_ref": ax1["name"],
                    "z_bits": z_bits, "z_signed": z_signed, "z_cm": cms.get(cm_name, default_cm),
                    "x_input": ax_descrs[0]["input"], "y_input": ax_descrs[1]["input"],
                    "z_hex": ref_bin[off:off + z_len].hex(),
                })
            elif typ == "CURVE":
                if len(ax_descrs) < 1 or not ax_descrs[0]["ref"]:
                    continue
                ax0 = axis_pts.get(ax_descrs[0]["ref"])
                if not ax0:
                    continue
                nx = ax0["nx"]
                z_len = nx * (z_bits // 8)
                if off + z_len > len(ref_bin):
                    continue
                shared_items.append({
                    "name": name, "desc": desc, "fn": fn_map.get(name, name.split("_")[0]),
                    "type": "CURVE", "layout": "SHARED", "rl": rl_name, "p574_off": off,
                    "nx": nx, "ny": 1, "x_ref": ax0["name"], "y_ref": None,
                    "z_bits": z_bits, "z_signed": z_signed, "z_cm": cms.get(cm_name, default_cm),
                    "x_input": ax_descrs[0]["input"], "y_input": "",
                    "z_hex": ref_bin[off:off + z_len].hex(),
                })

    # 3. Key-module VALUE scalars
    scalars: list[dict] = []
    for m in re.finditer(
        r'/begin CHARACTERISTIC\s+(\S+)\s+"([^"]*)"\s+VALUE\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+\S+\s+(\S+)',
        a2l_text,
    ):
        name, desc, ah, rl_name, cm_name = m.groups()
        if key_mods and name.split("_")[0] not in key_mods:
            continue
        rl = rls.get(rl_name, {})
        if "FNC_VALUES" not in rl:
            continue
        v_rl = rl["FNC_VALUES"]
        if v_rl["dtype"] == "FLOAT32_IEEE" or v_rl["bits"] not in (8, 16, 32):
            continue
        off = int(ah, 16) - base_addr
        sz = v_rl["bits"] // 8
        if not (16 <= off < len(ref_bin) - sz - 16):
            continue
        ctx = ref_bin[off - 12:off + sz + 12]
        if len(set(ctx)) <= 2:
            continue
        scalars.append({
            "name": name, "desc": desc, "fn": fn_map.get(name, name.split("_")[0]),
            "p574_off": off, "bits": v_rl["bits"], "signed": v_rl["signed"],
            "cm": cms.get(cm_name, default_cm),
            "pre12": ref_bin[off - 12:off].hex(),
            "val_hex": ref_bin[off:off + sz].hex(),
            "post12": ref_bin[off + sz:off + sz + 12].hex(),
        })

    inline_items.sort(key=lambda x: x["p574_off"])
    shared_items.sort(key=lambda x: x["p574_off"])
    scalars.sort(key=lambda x: x["p574_off"])
    ext_db = {
        "axis_pts": axis_pts,
        "shared_items": shared_items,
        "scalars": scalars,
    }
    return inline_items, ext_db
