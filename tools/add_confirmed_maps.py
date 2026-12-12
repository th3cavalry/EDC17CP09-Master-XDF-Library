#!/usr/bin/env python3
"""Add maps that an independent map finder lists for one SW (address + size), verify them in the stock bin, and
propagate them to sibling SWs by axis-byte signature.

For a listed map at Z with R rows x C cols the library layout is [Y axis: R x u16][X axis: C x u16][Z data]; the map is only added
when both axes read as ascending in the stock bin. Scaling is copied from the nearest existing map of the same kind (flagged unverified).
Usage: add_confirmed_maps.py XDF_DIR(v2.5 files) BIN_DIR OUT_DIR EVIDENCE_DIR
Inputs: tools/external_maplists.json  {SW: [[addr, rows, cols, group, k], ...]}   (address/size/kind only)
"""
import copy, csv, json, re, struct, sys, time, collections
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
_lp = HERE / 'external_maplists.json'
LISTS = json.loads(_lp.read_text()) if _lp.exists() else {}
FAM = {'M57': ['SW1037399047_E90_M57TU2', 'SW1037513589_E70_M57TU2', 'SW1037513590_E70_M57TU2', 'SW1037516282_E70-E90_M57TU2',
               'SW1037523267_E70_M57TU2', 'SW1037550611_E70_M57TU2', 'SW1037550612_E70-E90_M57TU2'],
       'N57': ['SW1037397456_E90_N57', 'SW1037397572_F01_N57', 'SW1037504248_E90_N57', 'SW1037504249_E90_N57', 'SW1037504251_E90_N57',
               'SW1037504257_E90_N57', 'SW1037504982_F07_N57', 'SW1037514074_F07_N57', 'V8T8_SWFL0000063E_F01_N57OL_EU5',
               'V8T8_SWFL00000640_F01_N57OL_EU3', 'V8T8_SWFL00000642_F01_N57TL', 'V8T8_SWFL00000736_F07_N57OL_EU5',
               'V8T8_SWFL00000738_F07_N57TL', 'V8T8_SWFL00000BA7_F07_N57OL_EU3']}
SRC = {'M57': 'SW1037550612_E70-E90_M57TU2', 'N57': 'SW1037504249_E90_N57'}
KIND = {   # group -> (my title, folder)
    'Driver wish': ('Accelerator Pedal Driver Wish Map', 'Driver demand & torque coordination'),
    'Torque monitoring': ('Torque Monitoring Limit Map', 'Torque monitoring (safety)'),
    'Torque limit by exhaust temperature': ('Torque Limit by Exhaust Temperature Map', 'Engine protection & limiters'),
    'Torque limiter': ('Engine Protection Torque Limiter Map', 'Engine protection & limiters'),
    'Torque limit for pulling away': ('Pulling-Away Torque Limit Curve', 'Engine protection & limiters'),
    'Rev limiter on a system fault': ('Fault Rev Limiter Curve', 'Engine protection & limiters'),
    'Rev limiter (torque by rpm)': ('Rev Limiter Torque-by-RPM Curve', 'Engine protection & limiters'),
    'Main injection timing': ('Main Injection Timing Map', 'Injection & fuel quantity'),
    'Injection energizing time': ('Injector Energizing Time Map', 'Injector drive & output stages'),
    'Boost actuator pilot duty': ('Boost Actuator Pilot Duty Map', 'Boost pressure control'),
    'Boost target map': ('Boost Pressure Target Map', 'Boost pressure control'),
    'Boost limit map': ('Boost Pressure Limit Map', 'Boost pressure control'),
    'Boost target LP stage': ('Boost Pressure Target Map (LP Stage)', 'Boost pressure control'),
    'Boost limit LP stage': ('Boost Pressure Limit Map (LP Stage)', 'Boost pressure control'),
    'Overboost fault threshold': ('Overboost Fault Threshold Map', 'Boost pressure control'),
    'Underboost fault threshold': ('Underboost Fault Threshold Map', 'Boost pressure control'),
    'Torque to IQ': ('Torque-to-Fuel Map', 'Injection & fuel quantity'),
    'Rail pressure target': ('Rail Pressure Target Map', 'Rail pressure & fuel supply'),
    'Lambda smoke limit': ('Lambda Smoke Limit Map', 'Smoke limitation'),
    'Clutch torque model': ('Clutch Torque Model Map', 'Gearbox & transmission'),
}
CAL = (0x180000, 0x1FE900)


def mono(v):
    return len(v) < 2 or (len(set(v)) > 1 and (all(v[i] <= v[i + 1] for i in range(len(v) - 1))))


def axes_ok(d, z, rows, cols):
    xa = z - 2 * cols; ya = xa - 2 * rows
    if ya < CAL[0] - 0x400: return None
    for sg in ('H', 'h'):
        x = struct.unpack_from('<%d%s' % (cols, sg), d, xa)
        y = struct.unpack_from('<%d%s' % (rows, sg), d, ya) if rows > 1 else (0, 1)
        if mono(x) and (rows == 1 or mono(y)): return (ya, xa)
    return None


def load(p): return ET.fromstring(Path(p).read_text(encoding='utf-8'))


def fix_indexcounts(root):
    """Keep each axis <indexcount> equal to the table's real column/row count (TunerPro reads it)."""
    for e in root.findall('XDFTABLE'):
        z = e.find("XDFAXIS[@id='z']/EMBEDDEDDATA")
        if z is None: continue
        for k, n in (('x', int(z.get('mmedcolcount') or 1)), ('y', int(z.get('mmedrowcount') or 1))):
            a = e.find(f"XDFAXIS[@id='{k}']")
            ic = a.find('indexcount') if a is not None else None
            if ic is not None and ic.text != str(n): ic.text = str(n)


def write(root, path):
    fix_indexcounts(root)
    ET.indent(root, space='  ')
    with open(path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n'); fh.write(ET.tostring(root, encoding='unicode')); fh.write('\n')


def tbl_info(e):
    ax = {a.get('id'): a for a in e.findall('XDFAXIS')}; z = ax['z'].find('EMBEDDEDDATA')
    return int(z.get('mmedaddress'), 16), int(z.get('mmedrowcount') or 1), int(z.get('mmedcolcount') or 1), ax


def spans(root):
    out = []
    for e in root:
        if e.tag == 'XDFTABLE':
            za, r, c, ax = tbl_info(e); lo = za
            for k in 'xy':
                m = ax[k].find('EMBEDDEDDATA') if k in ax else None
                if m is not None and m.get('mmedaddress'): lo = min(lo, int(m.get('mmedaddress'), 16))
            out.append((lo, za + r * c * max(int(ax['z'].find('EMBEDDEDDATA').get('mmedelementsizebits') or 16) // 8, 1), e))
        elif e.tag == 'XDFCONSTANT':
            m = e.find('EMBEDDEDDATA'); a = int(m.get('mmedaddress'), 16); out.append((a, a + int(m.get('mmedelementsizebits')) // 8, e))
    return out


def resolve_list(sw, d):
    """list entries -> [(z, rows, cols, group, k)] with rows/k resolved against the stock bin"""
    out = []; prev = collections.defaultdict(int)
    for z, rows, cols, grp, k in LISTS[sw]: out.append((z, rows, cols, grp, k))
    return out


SKEL = None


def build_table(tpl, title, desc, cat_id, uid, z, rows, cols, ya, xa, scale):
    e = copy.deepcopy(SKEL); e.set('uniqueid', f'0x{uid:X}')
    e.find('title').text = title; e.find('description').text = desc; e.find('CATEGORYMEM').set('category', str(cat_id))
    ax = {a.get('id'): a for a in e.findall('XDFAXIS')}
    for k, a in ax.items():
        m = a.find('EMBEDDEDDATA')
        s = scale[k] if not (scale.get('legacy') and k in 'xy') else dict(u='', eq='X', dec='0', fl='0x02')
        a.find('units').text = s['u']
        a.find('MATH').set('equation', s['eq'])
        if a.find('decimalpl') is not None: a.find('decimalpl').text = s['dec']
        m.set('mmedtypeflags', s['fl'])
    zz = ax['z'].find('EMBEDDEDDATA'); zz.set('mmedaddress', f'0x{z:X}'); zz.set('mmedrowcount', str(rows)); zz.set('mmedcolcount', str(cols))
    xx = ax['x'].find('EMBEDDEDDATA'); xx.set('mmedaddress', f'0x{xa:X}'); xx.set('mmedcolcount', str(cols))
    yy = ax['y'].find('EMBEDDEDDATA'); yy.set('mmedaddress', f'0x{ya:X}'); yy.set('mmedcolcount', str(rows))
    return e


def scale_of(e):
    ax = {a.get('id'): a for a in e.findall('XDFAXIS')}; s = {}
    for k, a in ax.items():
        u = a.find('units'); dp = a.find('decimalpl'); m = a.find('EMBEDDEDDATA')
        s[k] = dict(u=(u.text or '') if u is not None else '', eq=a.find('MATH').get('equation'), dec=dp.text if dp is not None else '1', fl=m.get('mmedtypeflags') or '0x02')
    s['legacy'] = not (ax['x'].find('EMBEDDEDDATA').get('mmedaddress') if 'x' in ax else None)
    return s


def main(xdf_dir, bin_dir, out_dir, ev_dir):
    xdf_dir, bin_dir, out_dir, ev_dir = map(Path, (xdf_dir, bin_dir, out_dir, ev_dir)); out_dir.mkdir(parents=True, exist_ok=True)
    roots, bins, ev = {}, {}, {}
    for fam in FAM.values():
        for sw in fam:
            roots[sw] = load(next(xdf_dir.glob(f'*{sw}_v2.5.xdf')))
            bins[sw] = next(bin_dir.rglob(f'{sw}_stock_2MB.bin')).read_bytes()[:0x200000]
            ev[sw] = {r['title']: r for r in csv.DictReader(open(ev_dir / f'evidence_{sw}.csv', encoding='utf-8'))}
    global SKEL
    SKEL = next(e for e in roots['SW1037504248_E90_N57'].findall('XDFTABLE') if 'Torque Limit by Exhaust Backpressure' in (e.find('title').text or ''))
    log = []; confirmed = collections.defaultdict(set); newscale = {}
    def cat_id(root, name):
        h = root.find('XDFHEADER'); cats = h.findall('CATEGORY')
        for c in cats:
            if c.get('name') == name: return int(c.get('index'), 16) + 1
        i = len(cats); el = ET.Element('CATEGORY', index=f'0x{i:X}', name=name)
        h.insert(list(h).index(cats[-1]) + 1, el); return i + 1
    def uid_next(root): return max(int(e.get('uniqueid'), 16) for e in root if e.get('uniqueid')) + 1
    def place(sw, z, rows, cols, grp, k, origin, srcsw, scale, tpl, sig_note):
        root, d = roots[sw], bins[sw]
        a = axes_ok(d, z, rows, cols)
        if not a: log.append((sw, hex(z), grp, 'skipped: axes not ascending in this bin')); return False
        ya, xa = a; zend = z + rows * cols * 2; lo = ya if rows > 1 else xa
        hits = [(l, h, e) for l, h, e in spans(root) if l < zend and lo < h]
        same = [t for t in hits if t[2].tag == 'XDFTABLE' and tbl_info(t[2])[0] == z]
        if same: confirmed[sw].add(f'0x{z:X}'); log.append((sw, hex(z), grp, 'already present (confirmed)')); return False
        for l, h, e in hits:
            t = e.find('title').text; row = ev[sw].get(t)
            if row and row['file'] == 'research': root.remove(e); log.append((sw, hex(z), grp, f'removed overlapping research entry: {t[:70]}'))
            else: log.append((sw, hex(z), grp, f'skipped: overlaps CORE-grade entry {t[:60]}')); return False
        title_base, folder = KIND.get(grp, (grp, 'Other / unclassified'))
        title = f"{title_base}{' ' + str(k) if k else ''} ({cols}x{rows}) [0x{z:X}]"
        desc = (f"Confidence: {origin} | Placement and size confirmed: {sig_note}. Axes read ascending in the stock bin (layout: Y axis, X axis, data). "
                f"Scaling copied from a same-kind map in {srcsw}{' (axes left raw: template axes were unknown)' if scale.get('legacy') else ''} - unverified, check units and factors against your stock read. Verify before editing.")
        e = build_table(tpl, title, desc, cat_id(root, folder), uid_next(root), z, rows, cols, ya, xa, scale)
        root.append(e); confirmed[sw].add(f'0x{z:X}'); log.append((sw, hex(z), grp, f'added: {title}')); return True
    # ---- source SWs
    for fam, sw in SRC.items():
        root, d = roots[sw], bins[sw]
        # templates: existing A2L-style tables by (group via list) in source SW (by address)
        byaddr = {tbl_info(e)[0]: e for e in root.findall('XDFTABLE')}
        items = LISTS[sw]
        gtpl = collections.defaultdict(list)
        for z, rows, cols, grp, k in items:
            if z in byaddr: gtpl[grp].append((rows, cols, k, byaddr[z]))
        if sw == SRC['N57']:   # N57 has few tables of its own: borrow templates from the M57 source
            m57 = roots[SRC['M57']]; mb = {tbl_info(e)[0]: e for e in m57.findall('XDFTABLE')}
            for z, rows, cols, grp, k in LISTS[SRC['M57']]:
                if z in mb: gtpl[grp].append((rows, cols, k, mb[z]))
        for z, rows, cols, grp, k in items:
            pool = sorted(gtpl[grp], key=lambda t: 0 if scale_of(t[3])['legacy'] is False else 1)
            c = [t for t in pool if (t[0], t[1]) == (rows, cols)] or pool
            c2 = [t for t in c if t[2] == k] or c
            if not c2: log.append((sw, hex(z), grp, 'skipped: no scaling template for this kind')); continue
            t = c2[0][3]; newscale[(sw, z)] = (scale_of(t), t, grp, k, rows, cols, c2[0][3].find('title').text)
            place(sw, z, rows, cols, grp, k, 'confirmed-external', sw, scale_of(t), t, 'listed at this address and size by an independent map finder')
    # ---- propagate to siblings by axis-byte signature (unique match, or ambiguous match resolved by the offset of the nearest unique anchor)
    for fam, srcsw in SRC.items():
        sd = bins[srcsw]; todo = [x for x in LISTS[srcsw] if (srcsw, x[0]) in newscale]
        for sw in FAM[fam]:
            if sw == srcsw: continue
            d = bins[sw]; found = {}
            for z, rows, cols, grp, k in todo:
                xa = z - 2 * cols; ya = xa - 2 * rows if rows > 1 else xa
                sig = sd[ya:z]
                if len(sig) < 8: continue
                pos = []; i = d.find(sig, CAL[0] - 0x1000)
                while i != -1 and i < CAL[1]: pos.append(i + len(sig)); i = d.find(sig, i + 1)
                found[z] = pos
            anchors = sorted((z, p[0] - z) for z, p in found.items() if len(p) == 1)
            for z, rows, cols, grp, k in todo:
                if z not in found: continue
                pos = found[z]; tz = None
                if len(pos) == 1: tz = pos[0]
                elif len(pos) > 1 and anchors:
                    delta = min(anchors, key=lambda t: abs(t[0] - z))[1]
                    if z + delta in pos: tz = z + delta
                if tz is None: log.append((sw, hex(z), grp, f'not propagated: axis signature found {len(pos)}x, no unique anchor match')); continue
                scale, tpl, g, kk, r_, c_, ttl = newscale[(srcsw, z)]
                place(sw, tz, rows, cols, grp, k, 'confirmed-sibling', srcsw, scale, tpl, f'same axis bytes as the confirmed map at 0x{z:X} in {srcsw}')
    for sw, root in roots.items():
        for e in root.findall('XDFTABLE'): pass
        write(root, out_dir / f'BMW_EDC17CP09_{sw}_v2.5.xdf')
    json.dump({sw: sorted(v) for sw, v in confirmed.items()}, open(out_dir / 'external_confirmed.json', 'w'), indent=1)
    with open(out_dir / 'add_log.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(['sw', 'address', 'kind', 'result']); w.writerows(log)
    c = collections.Counter(r[3].split(':')[0] for r in log); print(dict(c))


if __name__ == '__main__': main(*sys.argv[1:5])
