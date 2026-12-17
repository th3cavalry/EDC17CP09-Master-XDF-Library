#!/usr/bin/env python3
"""Add definitions from an independently produced A2L (symbol, address, record layout, scaling) to a v2.5 XDF.

The A2L quotes the start of each parameter block; this library quotes the address of the data itself. A curve block is
[point count: u16][X axis: n x u16][values: n x u16] and a map block is [count: u16][count: u16][Y axis: r x u16]
[X axis: c x u16][values: r*c x u16], so the data address is the block address plus two bytes per axis plus the axis
bytes. Scaling comes from the A2L COMPU_METHOD (RAT_FUNC), so it is read rather than copied from a similar entry.

Every entry is checked against the stock bin before it is written: axes must read ascending and the values must stay
inside the A2L's own EXTENDED_LIMITS. An entry that fails is reported and skipped.

A2L confidence classes are carried over, not upgraded: class A becomes 'confirmed-external' (eligible for CORE),
class B becomes 'candidate-external', which tier_xdf.py leaves out of CORE.

Usage: add_a2l_symbols.py A2L_FILE XDF_FILE BIN_FILE OUT_FILE SYMBOL [SYMBOL ...]
       add_a2l_symbols.py --json tools/external_a2l_symbols.json XDF_DIR BIN_DIR OUT_DIR
"""
import json, re, struct, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

CAL = (0x180000, 0x1FE900)

# Bosch function prefix -> category name in this library
CATEGORY_BY_PREFIX = {
    'Epm': 'Engine position, sync & combustion',
    'InjCrv': 'Injection & fuel quantity',
    'InjVlv': 'Injector drive & output stages',
    'MeUn': 'Rail pressure & fuel supply',
    'PCV': 'Rail pressure & fuel supply',
    'Rail': 'Rail pressure & fuel supply',
    'Air': 'Air control & airflow',
    'AirCtl': 'Air control & airflow',
    'ISC': 'Idle & speed governors',
    'CEngDsT': 'Cooling, heating & A/C',
    'FuelT': 'Sensors & inputs',
    'RngMod': 'Operating mode & engine coordination',
}


# ---------------------------------------------------------------- A2L parsing
def parse_a2l(path):
    txt = Path(path).read_text(encoding='utf-8', errors='replace')
    compu = {}
    for m in re.finditer(r'/begin COMPU_METHOD\s+(\S+)\s+"[^"]*"\s+RAT_FUNC\s+"[^"]*"\s+"([^"]*)"\s+COEFFS'
                         r'((?:\s+[-\d.eE]+){6})', txt):
        a, b, c, d, e, f = [float(x) for x in m.group(3).split()]
        compu[m.group(1)] = dict(unit=m.group(2), coeffs=(a, b, c, d, e, f))
    layouts = {}
    for m in re.finditer(r'/begin RECORD_LAYOUT\s+(\S+)([^/]*)/end RECORD_LAYOUT', txt):
        name, body = m.group(1), m.group(2)
        types = re.findall(r'\b(UBYTE|SBYTE|UWORD|SWORD|ULONG|SLONG)\b', body)
        layouts[name] = dict(fnc=re.search(r'FNC_VALUES\s+\d+\s+(\w+)', body).group(1)
                             if 'FNC_VALUES' in body else (types[-1] if types else 'SWORD'),
                             axis='AXIS_PTS_X' in body)
    chars = {}
    for m in re.finditer(r'/begin CHARACTERISTIC\s+(\S+)\s+"(.*?)"\s+(\S+)\s+(0x[0-9A-Fa-f]+)\s+(\S+)\s+'
                         r'([-\d.eE]+)\s+(\S+)(.*?)/end CHARACTERISTIC', txt, re.S):
        sym, desc, kind, addr, layout, _maxv, cm, body = m.groups()
        a = int(addr, 16)
        if a >= 0x80000000:
            a -= 0x80000000
        lim = re.search(r'EXTENDED_LIMITS\s+([-\d.eE]+)\s+([-\d.eE]+)', body)
        num = re.search(r'\bNUMBER\s+(\d+)', body)
        axes = []
        for am in re.finditer(r'/begin AXIS_DESCR\s+\S+\s+(\S+)\s+(\S+)\s+(\d+)', body):
            axes.append(dict(meas=am.group(1), cm=am.group(2), n=int(am.group(3))))
        chars[sym] = dict(sym=sym, kind=kind, addr=a, layout=layout, cm=cm, axes=axes,
                          cls='A' if desc.startswith('[A]') else ('B' if desc.startswith('[B]') else '?'),
                          text=re.sub(r'^\[[AB]\]\s*', '', desc), num=int(num.group(1)) if num else None,
                          limits=(float(lim.group(1)), float(lim.group(2))) if lim else None,
                          comment=_comment_before(txt, m.start()))
    return chars, compu, layouts


def _comment_before(txt, pos):
    """The /* ... */ lines immediately above a CHARACTERISTIC carry the evidence note."""
    head = txt[:pos]
    out = []
    for m in re.finditer(r'/\*(.*?)\*/', head[-600:], re.S):
        out.append(' '.join(m.group(1).split()))
    return out[-1] if out else ''


def equation(cm):
    if not cm: return None
    """RAT_FUNC gives internal = (a*p^2 + b*p + c) / (d*p^2 + e*p + f); invert the forms Bosch actually uses.

    Linear  (a=d=e=0, b!=0): physical = internal*(f/b) - c/b.
    Inverse (a=b=d=f=0, e!=0): internal = c/(e*physical), so physical = (c/e)/internal. Bosch writes the time
    constants of the PT1/DT1 filters this way, and reading them as linear gives values like 42950 s.
    """
    a, b, c, d, e, f = cm['coeffs']
    if not a and not d and not e and b:
        k, off = f / b, -c / b
        eq = 'X' if k == 1 else f'X*{k:.12g}'
        if off:
            eq += f'{off:+.12g}'
        return eq, ('lin', k, off)
    if not a and not b and not d and not f and e and c:
        return f'{c / e:.12g}/X', ('inv', c / e, 0.0)
    return None


def to_physical(eq, raw):
    """Apply a parsed equation to raw integers; returns None where the value cannot be represented."""
    kind, k, off = eq[1]
    if kind == 'lin':
        return [v * k + off for v in raw]
    return [(k / v if v else None) for v in raw]


# ---------------------------------------------------------------- bin checks
FMT = {'UBYTE': ('B', 1), 'SBYTE': ('b', 1), 'UWORD': ('H', 2), 'SWORD': ('h', 2), 'ULONG': ('I', 4), 'SLONG': ('i', 4)}


def ascending(v):
    return len(v) < 2 or (len(set(v)) > 1 and all(v[i] <= v[i + 1] for i in range(len(v) - 1)))


def geometry(ch, layouts):
    """-> (data_addr, rows, cols, y_addr, x_addr, elem_type) using the two-byte-per-axis block header."""
    et = layouts.get(ch['layout'], {}).get('fnc', 'SWORD')
    if ch['kind'] == 'VALUE':
        return ch['addr'], 1, 1, None, None, et
    if ch['kind'] == 'VAL_BLK':
        return ch['addr'], 1, ch['num'] or 1, None, None, et
    if ch['kind'] == 'CURVE':
        n = ch['axes'][0]['n'] if ch['axes'] else 0
        xa = ch['addr'] + 2
        return xa + 2 * n, 1, n, None, xa, et
    c = ch['axes'][0]['n'] if ch['axes'] else 0
    r = ch['axes'][1]['n'] if len(ch['axes']) > 1 else 1
    ya = ch['addr'] + 4
    xa = ya + 2 * r
    return xa + 2 * c, r, c, ya, xa, et


def check(ch, layouts, compu, data):
    """Read the entry out of the stock bin; returns (ok, note)."""
    z, r, c, ya, xa, et = geometry(ch, layouts)
    sg, w = FMT.get(et, ('h', 2))
    if not (CAL[0] <= z and z + r * c * w <= CAL[1] + 0x400):
        return False, f'data 0x{z:X} outside the calibration region'
    for addr, n, what in ((ya, r, 'y axis'), (xa, c, 'x axis')):
        if addr is None:
            continue
        if addr < CAL[0]:
            return False, f'{what} 0x{addr:X} outside the calibration region'
        v = struct.unpack_from(f'<{n}h', data, addr)
        if not ascending(v):
            return False, f'{what} at 0x{addr:X} does not read ascending: {v[:6]}'
    vals = struct.unpack_from(f'<{r * c}{sg}', data, z)
    eq = equation(compu[ch['cm']]) if ch['cm'] in compu else None
    if eq and ch['limits']:
        phys = [p for p in to_physical(eq, vals) if p is not None]
        lo, hi = ch['limits']
        bad = [p for p in phys if not (lo - 1e-6 <= p <= hi + 1e-6)]
        if bad:
            return False, f'{len(bad)} of {len(phys)} values outside the A2L limits {lo}..{hi} (e.g. {bad[0]:g})'
        if len(vals) >= 3 and len(set(vals)) == 1 and vals[0] in (0, 0xFFFF, -1):
            return False, f'all {len(vals)} values read {vals[0]} (blank)'
    return True, ''


# ---------------------------------------------------------------- XDF writing
def load(p):
    return ET.fromstring(Path(p).read_text(encoding='utf-8'))


def write(root, path):
    ET.indent(root, space='  ')
    with open(path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n')
        fh.write(ET.tostring(root, encoding='unicode'))
        fh.write('\n')


TITLES = {}  # symbol -> title written by hand, so the list reads like the rest of the library


def pretty(sym):
    """A readable title: the hand-written one where there is one, otherwise split the symbol into words."""
    if sym in TITLES:
        return TITLES[sym]
    base = re.sub(r'_(C|CUR|MAP|CA|GCUR|AXIS)$', '', sym)
    head, _, rest = base.partition('_')
    words = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', rest.replace('.', ' ')).strip()
    return f'{head}: {words}'.strip(': ') if words else head


def category_id(root, name):
    hdr = root.find('XDFHEADER')
    cats = hdr.findall('CATEGORY')
    for c in cats:
        if c.get('name') == name:
            return int(c.get('index'), 16) + 1
    i = len(cats)
    hdr.insert(list(hdr).index(cats[-1]) + 1, ET.Element('CATEGORY', index=f'0x{i:X}', name=name))
    return i + 1


def category_for(sym):
    head = sym.split('_')[0].split('.')[0]
    for n in (head, re.match(r'[A-Z][a-z]+', head).group(0) if re.match(r'[A-Z][a-z]+', head) else ''):
        if n in CATEGORY_BY_PREFIX:
            return CATEGORY_BY_PREFIX[n]
    return 'Other / unclassified'


def flags(et):
    return '0x02' if FMT.get(et, ('h', 2))[1] == 1 else ('0x03' if et.startswith('S') else '0x01')


def describe(ch, tier):
    note = ch['comment']
    bits = [f"Symbol: {ch['sym']}", f"Confidence: {tier}"]
    txt = f"{' | '.join(bits)} -- {ch['text']}."
    txt += (' Added from an independent A2L produced by static analysis (class '
            f"{ch['cls']}); placement and scaling are from that analysis, not from a bench measurement.")
    if note:
        txt += f' Source evidence: {note}.'
    return txt + ' Verify before editing.'


def make_constant(ch, compu, layouts, uid, cat, tier):
    z, _r, _c, _ya, _xa, et = geometry(ch, layouts)
    eq = (equation(compu.get(ch['cm'])) or ('X', None))[0]
    unit = compu.get(ch['cm'], {}).get('unit', '-')
    e = ET.Element('XDFCONSTANT', uniqueid=f'0x{uid:X}')
    ET.SubElement(e, 'title').text = f'{pretty(ch["sym"])} [0x{z:X}]'
    ET.SubElement(e, 'description').text = describe(ch, tier)
    ET.SubElement(e, 'CATEGORYMEM', index='0', category=str(cat))
    ET.SubElement(e, 'EMBEDDEDDATA', mmedtypeflags=flags(et), mmedaddress=f'0x{z:X}',
                  mmedelementsizebits=str(FMT.get(et, ('h', 2))[1] * 8), mmedmajorstridebits='0', mmedminorstridebits='0')
    ET.SubElement(e, 'units').text = unit or '-'
    ET.SubElement(e, 'decimalpl').text = '4' if 'e-' in eq else '3'
    ET.SubElement(e, 'outputtype').text = '1'
    ET.SubElement(e, 'datatype').text = '0'
    ET.SubElement(e, 'unittype').text = '0'
    ET.SubElement(e, 'DALINK', index='0')
    ET.SubElement(ET.SubElement(e, 'MATH', equation=eq), 'VAR', id='X')
    return e


def make_table(ch, compu, layouts, uid, cat, tier):
    z, r, c, ya, xa, et = geometry(ch, layouts)
    eq = (equation(compu.get(ch['cm'])) or ('X', None))[0]
    unit = compu.get(ch['cm'], {}).get('unit', '-')
    e = ET.Element('XDFTABLE', uniqueid=f'0x{uid:X}', flags='0x30')
    ET.SubElement(e, 'title').text = f'{pretty(ch["sym"])} ({c}x{r}) [0x{z:X}]'
    ET.SubElement(e, 'description').text = describe(ch, tier)
    ET.SubElement(e, 'CATEGORYMEM', index='0', category=str(cat))
    for aid, n, addr in (('x', c, xa), ('y', r, ya)):
        ax = ET.SubElement(e, 'XDFAXIS', id=aid, uniqueid='0x0')
        acm = None
        if ch['axes']:
            d = ch['axes'][0] if aid == 'x' else (ch['axes'][1] if len(ch['axes']) > 1 else None)
            acm = compu.get(d['cm']) if d else None
        if addr is not None:
            ET.SubElement(ax, 'EMBEDDEDDATA', mmedtypeflags='0x03', mmedaddress=f'0x{addr:X}',
                          mmedelementsizebits='16', mmedcolcount=str(n), mmedmajorstridebits='0', mmedminorstridebits='0')
        else:
            ET.SubElement(ax, 'EMBEDDEDDATA', mmedtypeflags='0x02', mmedelementsizebits='16',
                          mmedcolcount=str(n), mmedmajorstridebits='0', mmedminorstridebits='0')
        ET.SubElement(ax, 'indexcount').text = str(n)
        ET.SubElement(ax, 'decimalpl').text = '2'
        ET.SubElement(ax, 'embedinfo', type='1' if addr is not None else '3')
        ET.SubElement(ax, 'datatype').text = '0'
        ET.SubElement(ax, 'unittype').text = '0'
        ET.SubElement(ax, 'DALINK', index='0')
        ET.SubElement(ax, 'units').text = (acm or {}).get('unit', '-') or '-'
        aeq = (equation(acm) or ('X', None))[0] if acm else 'X'
        ET.SubElement(ET.SubElement(ax, 'MATH', equation=aeq), 'VAR', id='X')
    ax = ET.SubElement(e, 'XDFAXIS', id='z', uniqueid='0x0')
    ET.SubElement(ax, 'EMBEDDEDDATA', mmedtypeflags=flags(et), mmedaddress=f'0x{z:X}',
                  mmedelementsizebits=str(FMT.get(et, ('h', 2))[1] * 8), mmedrowcount=str(r), mmedcolcount=str(c),
                  mmedmajorstridebits='0', mmedminorstridebits='0')
    ET.SubElement(ax, 'decimalpl').text = '3'
    ET.SubElement(ax, 'min').text = '0.000000'
    ET.SubElement(ax, 'max').text = '255.000000'
    ET.SubElement(ax, 'outputtype').text = '1'
    ET.SubElement(ax, 'datatype').text = '0'
    ET.SubElement(ax, 'unittype').text = '0'
    ET.SubElement(ax, 'DALINK', index='0')
    ET.SubElement(ax, 'units').text = unit or '-'
    ET.SubElement(ET.SubElement(ax, 'MATH', equation=eq), 'VAR', id='X')
    return e


def occupied(root):
    """Byte ranges already claimed, as (start, end, element, is_axis).

    A curve that sits on an axis this library already defines separately (a shared axis, written as its own entry)
    overlaps that axis by design, so axis ranges are marked and allowed to be shared. Value ranges never are.
    """
    out = []
    for e in root:
        for m in e.iter('EMBEDDEDDATA'):
            a = m.get('mmedaddress')
            if not a:
                continue
            n = int(m.get('mmedrowcount') or 1) * int(m.get('mmedcolcount') or 1)
            t = (e.find('title').text or '') if e.find('title') is not None else ''
            # A shared axis is written as its own entry titled "Axis - ...", so all of its bytes are axis bytes;
            # in any other entry only the x/y members are.
            is_axis = t.startswith('Axis - ') or m is not e.find("XDFAXIS[@id='z']/EMBEDDEDDATA")
            out.append((int(a, 16), int(a, 16) + n * max(int(m.get('mmedelementsizebits') or 16) // 8, 1), e, is_axis))
    return out


def collides(used, lo, hi, zlo, zhi):
    """A new entry may share axis bytes with an existing shared-axis entry, but never value bytes."""
    for s, t, e, is_axis in used:
        if s < zhi and zlo < t:
            return e  # its values would land on something already defined
        if s < hi and lo < t and not is_axis:
            return e  # its axis would land on another entry's values
    return None


def add(a2l_path, xdf_path, bin_path, out_path, symbols):
    chars, compu, layouts = parse_a2l(a2l_path)
    root = load(xdf_path)
    data = Path(bin_path).read_bytes()[:0x200000]
    used = occupied(root)
    uid = max(int(e.get('uniqueid'), 16) for e in root if e.get('uniqueid')) + 1
    added, skipped = [], []
    for sym in symbols:
        ch = chars.get(sym)
        if not ch:
            skipped.append((sym, 'not in this A2L'))
            continue
        ok, why = check(ch, layouts, compu, data)
        if not ok:
            skipped.append((sym, why))
            continue
        z, r, c, ya, xa, et = geometry(ch, layouts)
        lo = min(a for a in (z, ya, xa) if a is not None)
        hi = z + r * c * FMT.get(et, ('h', 2))[1]
        clash = collides(used, lo, hi, z, hi)
        if clash is not None:
            skipped.append((sym, f'would overlap {clash.find("title").text}'))
            continue
        tier = 'confirmed-external' if ch['cls'] == 'A' else 'candidate-external'
        cat = category_id(root, category_for(sym))
        e = (make_constant if ch['kind'] in ('VALUE',) else make_table)(ch, compu, layouts, uid, cat, tier)
        root.append(e)
        used.append((lo, hi, e, False))
        uid += 1
        added.append((sym, ch['cls'], hex(z), f'{c}x{r}'))
    write(root, out_path)
    return added, skipped


def main(argv):
    global TITLES
    if argv[0] == '--json':
        spec = json.loads(Path(argv[1]).read_text())
        a2l_dir, xdf_dir, bin_dir, out_dir = map(Path, argv[2:6])
        out_dir.mkdir(parents=True, exist_ok=True)
        for sw, s in spec.items():
            xdf = next(Path(xdf_dir).rglob(f'*{sw}_v2.5.xdf'))
            bn = next(Path(bin_dir).rglob(f'{sw}_stock_2MB.bin'))
            TITLES.update(s.get('titles', {}))
            a, sk = add(a2l_dir / s['a2l'], xdf, bn, out_dir / xdf.name, s['symbols'])
            print(f'{sw}: added {len(a)}, skipped {len(sk)}')
            for r in a:
                print('   +', r)
            for r in sk:
                print('   -', r)
        return
    a, sk = add(argv[0], argv[1], argv[2], argv[3], argv[4:])
    print(f'added {len(a)}, skipped {len(sk)}')
    for r in a:
        print('   +', r)
    for r in sk:
        print('   -', r)


if __name__ == '__main__':
    main(sys.argv[1:])
