"""Bosch ASAP2 (.a2l) + Intel HEX reference loader and full parameter index.

Fixes relative to tools/a2l_parser.py:
  * RESERVED record-layout fields and ASAP2 alignment (ALIGNMENT_WORD/LONG) are honoured
    (CurTKL_* curves were placed one byte early before).
  * Descriptions containing doubled quotes ("") are parsed (85 P574 parameters were skipped).
  * VALUE, VAL_BLK, ASCII, MAP, CURVE and AXIS_PTS are all indexed.
  * The A9 module pointer table keeps its last entry.
"""
from __future__ import annotations
import re, struct, zipfile, bisect
from pathlib import Path

SZ = {'UBYTE': 1, 'SBYTE': 1, 'BYTE': 1, 'UWORD': 2, 'SWORD': 2, 'WORD': 2,
      'ULONG': 4, 'SLONG': 4, 'LONG': 4, 'FLOAT32_IEEE': 4}
SIGNED = {'SBYTE', 'SWORD', 'SLONG'}
Q = r'"((?:[^"]|"")*)"'
BASE = 0x80000000


def load_hex(raw: bytes, base: int = BASE, size: int = 0x200000) -> bytes:
    """Intel HEX -> flat image. A raw 2 MB/4 MB binary is passed through (first 2 MB)."""
    if not raw.lstrip().startswith(b':'):
        if len(raw) in (size, 2 * size):
            return raw[:size]
        raise ValueError(f'not Intel HEX and not a {size:#x}-byte binary ({len(raw)} bytes)')
    buf = bytearray(b'\xff' * size)
    ulba = usba = 0
    for ln, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not s.startswith(b':'):
            continue
        try:
            rec = bytes.fromhex(s[1:].decode('ascii'))
        except ValueError as e:
            raise ValueError(f'HEX line {ln}: {e}')
        if (sum(rec) & 0xFF) != 0:
            raise ValueError(f'HEX line {ln}: checksum error')
        n, off, t = rec[0], (rec[1] << 8) | rec[2], rec[3]
        d = rec[4:4 + n]
        if t == 0:
            a = ulba + usba + off - base
            if 0 <= a and a + n <= size:
                buf[a:a + n] = d
        elif t == 1:
            break
        elif t == 2:
            usba = ((d[0] << 8) | d[1]) << 4
        elif t == 4:
            ulba = ((d[0] << 8) | d[1]) << 16
    return bytes(buf)


def load_reference(zip_path=None, a2l_path=None, hex_path=None):
    if zip_path:
        with zipfile.ZipFile(zip_path) as zf:
            names = [n for n in zf.namelist() if not n.endswith('/') and not Path(n).name.startswith('._')]
            a2l = [n for n in names if n.lower().endswith('.a2l')]
            img = [n for n in names if n.lower().endswith(('.hex', '.bin'))]
            if len(a2l) != 1 or len(img) != 1:
                raise ValueError('zip must contain exactly one .a2l and one .hex/.bin')
            return zf.read(a2l[0]).decode('latin1'), load_hex(zf.read(img[0])), {'a2l': a2l[0], 'hex': img[0]}
    if not (a2l_path and hex_path):
        raise ValueError('give --a2l-zip or both --a2l and --hex')
    return (Path(a2l_path).read_text(encoding='latin1'), load_hex(Path(hex_path).read_bytes()),
            {'a2l': Path(a2l_path).name, 'hex': Path(hex_path).name})


def _fmt(v: float) -> str:
    s = f'{v:.12f}'.rstrip('0').rstrip('.')
    return s if s not in ('', '-0') else '0'


def parse_compu(text: str) -> dict:
    vtabs = {}
    for m in re.finditer(r'/begin COMPU_VTAB\s+(\S+)\s+' + Q + r'\s+TAB_VERB\s+\d+(.*?)/end COMPU_VTAB', text, re.S):
        vtabs[m.group(1)] = [(int(float(k)), v.replace('""', '"')) for k, v in re.findall(r'([-\d.]+)\s+' + Q, m.group(3))]
    out = {}
    for m in re.finditer(r'/begin COMPU_METHOD\s+(\S+)\s+' + Q + r'\s+(\S+)\s+' + Q + r'\s+' + Q + r'(.*?)/end COMPU_METHOD', text, re.S):
        name, _d, kind, fmt, unit, body = m.groups()
        dec = 2
        fm = re.search(r'\.(\d+)', fmt)
        if fm:
            dec = min(int(fm.group(1)), 4)
        scale, offset, eq = 1.0, 0.0, 'X'
        if kind == 'RAT_FUNC':
            cm = re.search(r'COEFFS' + r'\s+([-\d.eE+]+)' * 6, body)
            if cm:
                a, b, c, d, e, f = map(float, cm.groups())
                if a == 0 and d == 0 and e == 0 and b != 0:
                    scale, offset = f / b, -c / b
        if abs(scale - 1) > 1e-12 or abs(offset) > 1e-12:
            eq = 'X' if abs(scale - 1) < 1e-12 else f'X*{_fmt(scale)}'
            if abs(offset) > 1e-12:
                eq += ('+' if offset >= 0 else '-') + _fmt(abs(offset))
        ref = re.search(r'COMPU_TAB_REF\s+(\S+)', body)
        out[name] = {'unit': unit.replace('""', '"'), 'dec': dec, 'eq': eq, 'scale': scale, 'offset': offset,
                     'kind': kind, 'vtab': vtabs.get(ref.group(1), []) if ref else []}
    return out


def parse_record_layouts(text: str) -> dict:
    rls = {}
    for m in re.finditer(r'/begin RECORD_LAYOUT\s+(\S+)(.*?)/end RECORD_LAYOUT', text, re.S):
        toks = m.group(2).split(); f = []; i = 0
        while i < len(toks):
            if toks[i] in ('NO_AXIS_PTS_X', 'NO_AXIS_PTS_Y', 'AXIS_PTS_X', 'AXIS_PTS_Y', 'FNC_VALUES', 'RESERVED'):
                f.append((int(toks[i + 1]), toks[i], toks[i + 2])); i += 3
            else:
                i += 1
        rls[m.group(1)] = sorted(f)
    return rls


def rd(buf, a, dt, n=1):
    s = SZ[dt]; f = {1: 'B', 2: 'H', 4: 'I'}[s]
    if dt == 'FLOAT32_IEEE':
        f = 'f'
    elif dt in SIGNED:
        f = f.lower()
    return list(struct.unpack_from('<' + f * n, buf, a))


def layout_at(buf, a, rl_fields, nxf=None, nyf=None, max_n=64):
    """Decode one record at address a following ASAP2 alignment. Returns dict or None."""
    cur = a; n = {}; r = {}
    for _pos, k, dt in rl_fields:
        s = SZ.get(dt)
        if s is None:
            return None
        if s > 1 and cur % s:
            cur += s - cur % s
        if cur + s > len(buf):
            return None
        if k == 'NO_AXIS_PTS_X':
            n['x'] = rd(buf, cur, dt)[0]; cur += s
        elif k == 'NO_AXIS_PTS_Y':
            n['y'] = rd(buf, cur, dt)[0]; cur += s
        elif k == 'RESERVED':
            cur += s
        elif k == 'AXIS_PTS_X':
            if not 1 <= n.get('x', 0) <= max_n:
                return None
            r['x'] = (cur, dt, n['x']); cur += n['x'] * s
        elif k == 'AXIS_PTS_Y':
            if not 1 <= n.get('y', 0) <= max_n:
                return None
            r['y'] = (cur, dt, n['y']); cur += n['y'] * s
        elif k == 'FNC_VALUES':
            nx = n.get('x', nxf or 1); ny = n.get('y', nyf or 1)
            r['z'] = (cur, dt, nx * ny); r['nx'] = nx; r['ny'] = ny; cur += nx * ny * s
    r['end'] = cur
    return r if cur <= len(buf) else None


def find_pointer_table(buf, lo, hi, min_len=50):
    """Longest run of little-endian pointers into [lo,hi) (absolute 0x8... addresses). Keeps the last entry."""
    best = (0, 0)
    s = 0
    while s + 4 <= len(buf):
        w = struct.unpack_from('<I', buf, s)[0]
        if lo <= w < hi:
            n = 0
            while s + 4 * (n + 1) <= len(buf) and lo <= struct.unpack_from('<I', buf, s + 4 * n)[0] < hi:
                n += 1
            if n > best[1]:
                best = (s, n)
            s += 4 * n
        else:
            s += 4
    s, n = best
    if n < min_len:
        return None, []
    return s, [struct.unpack_from('<I', buf, s + 4 * i)[0] - BASE for i in range(n)]


class Reference:
    """Indexed reference project (A2L + matching flash image)."""
    def __init__(self, a2l_text: str, img: bytes):
        self.text, self.bin = a2l_text, img
        self.cms = parse_compu(a2l_text)
        self.rls = parse_record_layouts(a2l_text)
        self.fn = {}
        for m in re.finditer(r'/begin FUNCTION\s+(\S+)\s+' + Q + r'(.*?)/end FUNCTION', a2l_text, re.S):
            dm = re.search(r'/begin DEF_CHARACTERISTIC(.*?)/end DEF_CHARACTERISTIC', m.group(3), re.S)
            if dm:
                for tok in dm.group(1).split():
                    self.fn.setdefault(tok, m.group(1))
        self.axes = {}
        for m in re.finditer(r'/begin AXIS_PTS\s+(\S+)\s+' + Q + r'\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+(\S+)\s+\S+\s+(\S+)\s+(\d+)', a2l_text):
            name, desc, ah, inp, rl, cm, maxp = m.groups()
            d = dict(name=name, kind='AXIS_PTS', desc=desc.replace('""', '"'), off=int(ah, 16) - BASE, rl=rl, cm=cm,
                     lo='', hi='', axes=[], shared=False, fn=self.fn.get(name))
            self._fill(d); self.axes[name] = d
        self.chars = {}
        for m in re.finditer(r'/begin CHARACTERISTIC\s+(\S+)\s+' + Q + r'\s+(\S+)\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)(.*?)/end CHARACTERISTIC', a2l_text, re.S):
            name, desc, typ, ah, rl, cm, lo, hi, body = m.groups()
            ax = []
            for am in re.finditer(r'/begin AXIS_DESCR\s+(\S+)\s+(\S+)\s+(\S+)\s+(\d+)(.*?)/end AXIS_DESCR', body, re.S):
                rm = re.search(r'AXIS_PTS_REF\s+(\S+)', am.group(5))
                ax.append(dict(attr=am.group(1), input=am.group(2), cm=am.group(3), maxp=int(am.group(4)), ref=rm.group(1) if rm else None))
            d = dict(name=name, kind=typ, desc=desc.replace('""', '"'), off=int(ah, 16) - BASE, rl=rl, cm=cm, lo=lo, hi=hi,
                     axes=ax, fn=self.fn.get(name))
            if typ in ('VAL_BLK', 'ASCII'):
                md = re.search(r'MATRIX_DIM\s+(\d+)\s+(\d+)(?:\s+(\d+))?', body); nm = re.search(r'\bNUMBER\s+(\d+)', body)
                if md:
                    d['nxf'], d['nyf'] = int(md.group(1)), int(md.group(2)) * (int(md.group(3)) if md.group(3) else 1)
                else:
                    d['nxf'], d['nyf'] = (int(nm.group(1)) if nm else 1), 1
            d['shared'] = typ in ('MAP', 'CURVE') and any(a['ref'] for a in ax)
            if d['shared']:
                d['nxf'] = self.axes[ax[0]['ref']]['nx'] if ax[0]['ref'] in self.axes else None
                d['nyf'] = (self.axes[ax[1]['ref']]['nx'] if len(ax) > 1 and ax[1]['ref'] in self.axes else None) if typ == 'MAP' else 1
            self._fill(d)
            self.chars[name] = d
        # calibration range and A9 module table of the reference
        offs = [d['off'] for d in self.chars.values()]
        self.cal_lo = min(offs); self.cal_hi = max(d['off'] + max(1, d['len']) for d in self.chars.values())
        self.a9, self.ptrs = find_pointer_table(img, BASE + self.cal_lo, BASE + self.cal_hi)
        self.ends = self.ptrs[1:] + [self.cal_hi]
        for d in list(self.chars.values()) + list(self.axes.values()):
            k = bisect.bisect_right(self.ptrs, d['off']) - 1
            d['mod'] = k if k >= 0 and d['off'] < self.ends[k] else -1
            d['rel'] = d['off'] - self.ptrs[d['mod']] if d['mod'] >= 0 else None

    def _fill(self, d):
        L = layout_at(self.bin, d['off'], self.rls[d['rl']], d.get('nxf'), d.get('nyf'), max_n=255)
        d['nx'] = d['ny'] = None; d['len'] = 0
        for key in ('x_dt', 'y_dt', 'z_dt', 'x_rel', 'y_rel', 'z_rel'):
            d[key] = None
        for _p, k, dt in self.rls[d['rl']]:
            if k == 'AXIS_PTS_X': d['x_dt'] = dt
            if k == 'AXIS_PTS_Y': d['y_dt'] = dt
            if k == 'FNC_VALUES': d['z_dt'] = dt
        if L:
            d['nx'], d['ny'], d['len'] = L.get('nx', L['x'][2] if 'x' in L else None), L.get('ny'), L['end'] - d['off']
            if d['kind'] == 'AXIS_PTS':
                d['nx'] = L['x'][2]; d['ny'] = None
            for k in ('x', 'y', 'z'):
                if k in L:
                    d[k + '_rel'] = L[k][0] - d['off']

    def elsize(self, d):
        for _p, k, dt in self.rls[d['rl']]:
            if k in ('NO_AXIS_PTS_X', 'FNC_VALUES'):
                return SZ[dt]
        return 1
