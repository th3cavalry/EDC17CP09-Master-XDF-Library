"""Read anchors from an existing TunerPro XDF and write an extended (or new) XDF."""
from __future__ import annotations
import re, collections, time
import xml.etree.ElementTree as ET
from a2l import SZ, SIGNED, rd
from locator import TIERS, mono

CAT_MAP = {
    'AccPed': 'Engine torque request', 'AirCtl': 'Air control', 'AFS': 'Air control', 'Air': 'Air control',
    'ASMod': 'Air / Exhaust model', 'ASDrf': 'Air / Exhaust model', 'CEngDsT': 'Engine thermal / cooling',
    'CoEng': 'Engine coordination / start-stop', 'CoEOM': 'Operating mode (EOM)', 'CoVeh': 'Vehicle coordination',
    'Conv': 'Transmission / converter', 'EGR': 'EGR system', 'EngPrt': 'Engine protection / limiters',
    'EngM': 'Engine torque limiters', 'FlSys': 'Fuel system', 'Glw': 'Glow plug system', 'HLSDem': 'Idle speed',
    'InjCrv': 'Injection system', 'InjCtl': 'Injection system', 'InjVlv': 'Injection system', 'MeUn': 'Rail pressure',
    'MoF': 'Torque monitoring', 'MoC': 'Torque monitoring', 'PCR': 'Boost pressure control', 'PFlt': 'DPF / Particulate filter',
    'Rail': 'Rail pressure', 'RailP': 'Rail pressure', 'SCR': 'SCR / AdBlue', 'Smk': 'Smoke limitation',
    'T15': 'Startup / Ignition', 'Tra': 'Gearbox torque limiter', 'Trq': 'Engine torque limiters',
    'VehV': 'Vehicle speed / cruise', 'ACCtl': 'A/C & accessories',
}
TIERTXT = {'verified': 'verified (own evidence: code reference width, map structure and/or data)',
           'bracketed': 'bracketed (between verified neighbours at the same offset shift)',
           'gap-aligned': 'gap-aligned (local alignment inside a changed struct, data-confirmed)',
           'sibling-matched': 'sibling-matched (identical bytes and context found once in this build, copied from a sibling SW placement; structure and firmware load width checked)'}
SYM = re.compile(r'\[([A-Za-z][A-Za-z0-9_\.]*)\]')


def category(name):
    p = name.split('_')[0]
    if p in CAT_MAP: return CAT_MAP[p]
    for k, v in CAT_MAP.items():
        if p.startswith(k): return v
    return f'Bosch A2L ({p})'


def data_addr(loc, d, a):
    if (d['kind'] in ('MAP', 'CURVE') and not d['shared']):
        return loc.lay(loc.b, a, d)['z'][0]
    if d['kind'] == 'AXIS_PTS':
        return loc.lay(loc.b, a, d)['x'][0]
    return a


DESC_SYM = re.compile(r'Bosch A2L(?: scalar)?:\s*([^,)\s]+)')


def _entries(root):
    for el in list(root.iter('XDFTABLE')) + list(root.iter('XDFCONSTANT')):
        t = el.findtext('title') or ''
        desc = el.findtext('description') or ''
        if el.tag == 'XDFTABLE':
            z = [a for a in el.findall('XDFAXIS') if a.get('id') == 'z']
            ed = z[0].find('EMBEDDEDDATA') if z else None
        else:
            ed = el.find('EMBEDDEDDATA')
        za = int(ed.get('mmedaddress'), 16) if ed is not None and ed.get('mmedaddress') else None
        m = SYM.search(t)
        dm = DESC_SYM.search(desc)
        sym = m.group(1) if m else (dm.group(1) if dm else None)
        yield el, t, sym, za, ed


def read_anchors(xdf_path, ref, loc):
    """symbol -> record address, only where a valid record really starts there in the target image."""
    root = ET.parse(xdf_path).getroot()
    seen = collections.Counter(); raw = []
    allc = {**ref.chars, **ref.axes}
    for el, t, sym, za, _ in _entries(root):
        if sym in allc and za is not None:
            seen[sym] += 1; raw.append((sym, za))
    anchors = {}
    for sym, za in raw:
        if seen[sym] > 1: continue
        d = allc[sym]
        if d['kind'] in ('MAP', 'CURVE') and not d['shared']:
            es = min(4, ref.elsize(d))
            for a in range(za - (za % es), max(0, za - 400), -es):
                L = loc.lay(loc.b, a, d)
                if L and L['z'][0] == za and mono(rd(loc.b, *L['x'])) and ('y' not in L or mono(rd(loc.b, *L['y']))):
                    anchors[sym] = a; break
        elif d['kind'] == 'AXIS_PTS':
            continue
        else:
            anchors[sym] = za
    return anchors, {s for s, c in seen.items() if c > 1}


def _cm(ref, name):
    return ref.cms.get(name, {'unit': '', 'dec': 2, 'eq': 'X', 'scale': 1.0, 'offset': 0.0, 'vtab': []})


def _flags(dt): return '0x03' if dt in SIGNED else '0x02'


def _axis(t, ref, aid, addr, cnt, dt, cmname):
    cm = _cm(ref, cmname)
    ax = ET.SubElement(t, 'XDFAXIS', id=aid, uniqueid='0x0')
    bits = str(8 * SZ[dt])
    ET.SubElement(ax, 'EMBEDDEDDATA', mmedtypeflags=_flags(dt), mmedaddress=f'0x{addr:X}', mmedelementsizebits=bits,
                  mmedcolcount=str(cnt), mmedmajorstridebits=bits, mmedminorstridebits='0')
    ET.SubElement(ax, 'units').text = cm['unit']; ET.SubElement(ax, 'indexcount').text = str(cnt)
    ET.SubElement(ax, 'decimalpl').text = str(cm['dec']); ET.SubElement(ax, 'embedinfo', type='1')
    ET.SubElement(ax, 'datatype').text = '0'; ET.SubElement(ax, 'unittype').text = '0'; ET.SubElement(ax, 'DALINK', index='0')
    m = ET.SubElement(ax, 'MATH', equation=cm['eq']); ET.SubElement(m, 'VAR', id='X')


def _index_axis(t, aid, cnt, label='Index'):
    ax = ET.SubElement(t, 'XDFAXIS', id=aid, uniqueid='0x0')
    ET.SubElement(ax, 'EMBEDDEDDATA', mmedelementsizebits='16', mmedmajorstridebits='-32', mmedminorstridebits='0')
    ET.SubElement(ax, 'units').text = label; ET.SubElement(ax, 'indexcount').text = str(cnt)
    ET.SubElement(ax, 'datatype').text = '0'
    ET.SubElement(ax, 'unittype').text = '0'; ET.SubElement(ax, 'DALINK', index='0')
    for i in range(cnt): ET.SubElement(ax, 'LABEL', index=str(i), value=str(i))
    m = ET.SubElement(ax, 'MATH', equation='X'); ET.SubElement(m, 'VAR', id='X')


def _z(t, ref, addr, rows, cols, dt, cmname):
    cm = _cm(ref, cmname); ax = ET.SubElement(t, 'XDFAXIS', id='z')
    ET.SubElement(ax, 'EMBEDDEDDATA', mmedtypeflags=_flags(dt), mmedaddress=f'0x{addr:X}', mmedelementsizebits=str(8 * SZ[dt]),
                  mmedrowcount=str(rows), mmedcolcount=str(cols), mmedmajorstridebits='0', mmedminorstridebits='0')
    ET.SubElement(ax, 'units').text = cm['unit']; ET.SubElement(ax, 'decimalpl').text = str(cm['dec'])
    ET.SubElement(ax, 'outputtype').text = '1'
    m = ET.SubElement(ax, 'MATH', equation=cm['eq']); ET.SubElement(m, 'VAR', id='X')


def new_root(sw, epk, cal_lo, cal_hi, author='th3cavalry'):
    root = ET.Element('XDFFORMAT', version='1.70'); h = ET.SubElement(root, 'XDFHEADER')
    ET.SubElement(h, 'flags').text = '0x1'
    ET.SubElement(h, 'deftitle').text = f'BMW EDC17CP09 SW {sw} (located from Bosch A2L)'
    ET.SubElement(h, 'description').text = (f'Calibration-only XDF (0x{cal_lo:X}-0x{cal_hi:X}) for SW {sw} ({epk}), generated by edc17_locator. '
        'Every entry states its confidence tier. Work in progress: verify addresses, axes and scaling against your own read and fix checksums before flashing.')
    ET.SubElement(h, 'author').text = author
    ET.SubElement(h, 'BASEOFFSET', offset='0', subtract='0')
    ET.SubElement(h, 'DEFAULTS', datasizeinbits='16', sigdigits='2', outputtype='1', signed='0', lsbfirst='1', float='0')
    ET.SubElement(h, 'REGION', type='0xFFFFFFFF', startaddress='0x0', size='0x200000', regioncolor='0x0', regionflags='0x0', name='Internal Flash (2MB)', desc='TC1796 Internal PFlash')
    return ET.ElementTree(root)


def build(loc, res, out_path, base_xdf=None, tr=None, sw='?', epk='?', author='th3cavalry', version=None):
    ref = loc.R; tr = tr or {}; stats = collections.Counter(); notes = {'fixed': [], 'named': [], 'overlap': [], 'status': {}}
    tree = ET.parse(base_xdf) if base_xdf else new_root(sw, epk, loc.CAL_LO, loc.CAL_HI, author=author)
    root = tree.getroot(); hdr = root.find('XDFHEADER')
    cats = {c.get('name'): int(c.get('index'), 16) + 1 for c in hdr.findall('CATEGORY')}
    def cat(name):
        if name not in cats:
            cid = max(cats.values(), default=0) + 1; cats[name] = cid
            ET.SubElement(hdr, 'CATEGORY', index=f'0x{cid - 1:X}', name=name)
        return cats[name]
    uids = [int(el.get('uniqueid'), 16) for el in root.iter() if el.tag in ('XDFTABLE', 'XDFCONSTANT') and el.get('uniqueid')]
    uid = max(uids, default=0xFFF) + 1
    allc = {**ref.chars, **ref.axes}
    # 1. fix CurTKL entries that point one byte early
    for el, t, sym, za, _ in list(_entries(root)):
        if el.tag != 'XDFTABLE' or sym not in allc or not allc[sym]['rl'].startswith('CurTKL'): continue
        d = allc[sym]; xs = [a for a in el.findall('XDFAXIS') if a.get('id') == 'x']
        if not xs or xs[0].find('EMBEDDEDDATA') is None: continue
        xa = int(xs[0].find('EMBEDDEDDATA').get('mmedaddress'), 16)
        L = loc.lay(loc.b, xa - 1, d)
        if L and L['x'][0] == xa + 1 and mono(rd(loc.b, *L['x'])):
            for ax in el.findall('XDFAXIS'):
                ed = ax.find('EMBEDDEDDATA')
                if ed is not None and ed.get('mmedaddress'):
                    ed.set('mmedaddress', f"0x{int(ed.get('mmedaddress'), 16) + 1:X}")
            el.find('title').text = re.sub(r'\[0x[0-9A-Fa-f]+\]\s*$', f'[0x{za + 1:X}]', t)
            ds = el.find('description') if el.find('description') is not None else ET.SubElement(el, 'description')
            ds.text = (ds.text or '') + ' [edc17_locator: address corrected +1 byte for CurTKL record layout (count, reserved, axis, values).]'
            notes['fixed'].append(sym)
    # existing occupancy: track Z-data bytes and X/Y axis bytes separately so
    # non-axis entries never collide with any existing Z-data OR axis bytes,
    # while AXIS_PTS ({shared axis}) entries may legitimately share bytes with axes.
    xocc_z = {}; xocc_ax = {}; xsym = collections.defaultdict(set); xtitles = []
    for el, t, sym, za, ed in _entries(root):
        if za is None: continue
        nb = int(ed.get('mmedrowcount') or 1) * int(ed.get('mmedcolcount') or 1) * int(ed.get('mmedelementsizebits') or 16) // 8
        for x in range(za, za + nb): xocc_z[x] = t
        notes.setdefault('xdf_spans', []).append((za, nb))
        if el.tag == 'XDFTABLE':
            for ax in el.findall('XDFAXIS'):
                if ax.get('id') not in ('x', 'y'): continue
                aed = ax.find('EMBEDDEDDATA')
                if aed is None or not aed.get('mmedaddress'): continue
                aa = int(aed.get('mmedaddress'), 16)
                acnt = int(aed.get('mmedcolcount') or ax.findtext('indexcount') or 1)
                abits = int(aed.get('mmedelementsizebits') or 16)
                anb = acnt * (abits // 8)
                for x in range(aa, aa + anb): xocc_ax.setdefault(x, t)
                notes['xdf_spans'].append((aa, anb))
        if sym: xsym[sym].add(za)
        else: xtitles.append((el, t, za))
    placed = {n: r for n, r in res.items() if r['tier'] in TIERS}
    zmap = {data_addr(loc, loc.by[n], r['addr']): n for n, r in placed.items()}
    # 2. name hand-labelled entries (never create duplicate Bosch symbols)
    named_syms = set()
    for el, t, za in xtitles:
        n = zmap.get(za)
        if not n or n in xsym or n in named_syms: continue
        d = loc.by[n]; el.find('title').text = t + f' [{n}]'
        ds = el.find('description') if el.find('description') is not None else ET.SubElement(el, 'description')
        ds.text = (ds.text or '') + f' [edc17_locator: identified as Bosch A2L {n} ({placed[n]["tier"]}). A2L: "{d["desc"]}". Check scaling against A2L conversion {d["cm"]}.]'
        notes['named'].append((t, za, n, placed[n]['tier']))
        named_syms.add(n)
    # 3. new entries
    els = []
    for n, r in sorted(placed.items(), key=lambda kv: kv[1]['addr']):
        d = loc.by[n]; a = r['addr']; zdt = d['z_dt'] or d['x_dt']; za = data_addr(loc, d, a)
        if n in xsym:
            notes['status'][n] = 'already in base XDF (same address)' if za in xsym[n] else 'CONFLICT with base XDF address'; continue
        if n in named_syms:
            notes['status'][n] = 'base XDF hand-named entry now carries this symbol'; continue
        if zdt == 'FLOAT32_IEEE' or d['x_dt'] == 'FLOAT32_IEEE':
            notes['status'][n] = 'not added (float32)'; stats['float'] += 1; continue
        if d['kind'] in ('MAP', 'CURVE') and not d['shared']:
            L = loc.lay(loc.b, a, d); s0, s1 = a, L['end']; z0, z1 = L['z'][0], L['end']
        elif d['kind'] == 'AXIS_PTS':
            L = loc.lay(loc.b, a, d); s0, s1 = L['x'][0], L['end']; z0, z1 = L['x'][0], L['end']
        else:
            L = None; s0, s1 = a, a + d['len']; z0, z1 = a, a + d['len']
        hit = next((xocc_z[x] for x in range(s0, s1) if x in xocc_z), None)
        if not hit and d['kind'] != 'AXIS_PTS':
            hit = next((xocc_ax[x] for x in range(z0, z1) if x in xocc_ax), None)
        if hit:
            notes['status'][n] = f'not added: overlaps entry "{hit[:60]}"'; notes['overlap'].append((n, r['tier'], s0, hit)); continue
        en = tr.get(n, {}); amb = ' {copy order unconfirmed}' if r.get('ambiguous_copy') else ''
        def title(dims, addr):
            return (f"{en['title']} [{n}]" if en.get('title') else n) + (f' ({dims})' if dims else '') + f' [0x{addr:X}]' + amb
        cm = _cm(ref, d['cm']); vt = '; '.join(f'{k}={v}' for k, v in cm['vtab'][:16])
        desc = (en.get('desc', '') + ' ' if en.get('desc') else '') + f'(Bosch A2L: {n}, function {d.get("fn") or "?"}; A2L text: "{d["desc"]}"). ' + \
               (f'Values: {vt}. ' if vt else '') + f'[edc17_locator: {TIERTXT[r["tier"]]}' + \
               ('; an identical copy exists nearby, order within the series is not confirmed' if amb else '') + '. Verify before editing.]'
        if L and d['kind'] in ('MAP', 'CURVE') and not d['shared'] and (L['nx'] > (d['nx'] or 0) or L['ny'] > (d['ny'] or 1)):
            # structure matched but the table is larger than the A2L allows: the symbol is probably a same-shaped neighbour
            desc = desc.replace('. Verify before editing.]', f'. Size check: SUSPECT - found {L["nx"]}x{L["ny"]} but the A2L allows at most {d["nx"]}x{d["ny"] or 1}; the symbol may belong to a different map. Verify before editing.]')
            notes.setdefault('size_suspect', []).append((n, f'0x{a:X}'))
        cid = cat(category(n) if d['kind'] != 'AXIS_PTS' else 'Shared axes (AXIS_PTS)')
        if d['kind'] == 'VALUE':
            c = ET.Element('XDFCONSTANT', uniqueid=f'0x{uid:X}'); uid += 1
            ET.SubElement(c, 'title').text = title(None, a)
            ET.SubElement(c, 'description').text = desc
            ET.SubElement(c, 'CATEGORYMEM', index='0', category=str(cid))
            ET.SubElement(c, 'EMBEDDEDDATA', mmedtypeflags=_flags(zdt), mmedaddress=f'0x{a:X}', mmedelementsizebits=str(8 * SZ[zdt]), mmedmajorstridebits='0', mmedminorstridebits='0')
            ET.SubElement(c, 'units').text = cm['unit']; ET.SubElement(c, 'decimalpl').text = str(cm['dec']); ET.SubElement(c, 'outputtype').text = '1'
            ET.SubElement(c, 'datatype').text = '0'; ET.SubElement(c, 'unittype').text = '0'; ET.SubElement(c, 'DALINK', index='0')
            m = ET.SubElement(c, 'MATH', equation=cm['eq']); ET.SubElement(m, 'VAR', id='X')
            for x in range(z0, z1): xocc_z[x] = n
            els.append(c); stats['VALUE'] += 1; notes['status'][n] = 'added'; continue
        t = ET.Element('XDFTABLE', uniqueid=f'0x{uid:X}', flags='0x0'); uid += 1
        tt = ET.SubElement(t, 'title'); ET.SubElement(t, 'CATEGORYMEM', index='0', category=str(cid))
        if d['kind'] in ('MAP', 'CURVE') and not d['shared']:
            if d['kind'] == 'MAP':
                tt.text = title(f"{L['ny']}x{L['nx']}", L['z'][0])
                _axis(t, ref, 'x', L['y'][0], L['ny'], L['y'][1], d['axes'][1]['cm'] if len(d['axes']) > 1 else 'NO_COMPU_METHOD')
                _axis(t, ref, 'y', L['x'][0], L['nx'], L['x'][1], d['axes'][0]['cm'] if d['axes'] else 'NO_COMPU_METHOD')
                _z(t, ref, L['z'][0], L['nx'], L['ny'], L['z'][1], d['cm'])
            else:
                tt.text = title(f"{L['nx']}x1", L['z'][0])
                _axis(t, ref, 'x', L['x'][0], L['nx'], L['x'][1], d['axes'][0]['cm'] if d['axes'] else 'NO_COMPU_METHOD')
                _index_axis(t, 'y', 1, ''); _z(t, ref, L['z'][0], 1, L['nx'], L['z'][1], d['cm'])
        elif d['kind'] in ('MAP', 'CURVE'):
            refs = [x['ref'] for x in d['axes']]; nx, ny = d['nx'], (d['ny'] or 1)
            def ax_loc(name, want):
                if name in placed and ref.axes.get(name):
                    La = loc.lay(loc.b, placed[name]['addr'], ref.axes[name])
                    if La and La['x'][2] == want: return La
                return None
            Lx = ax_loc(refs[0], nx) if refs else None; Ly = ax_loc(refs[1], ny) if d['kind'] == 'MAP' and len(refs) > 1 else None
            ok = Lx is not None and (d['kind'] == 'CURVE' or Ly is not None)
            tt.text = title(f'{ny}x{nx}' if d['kind'] == 'MAP' else f'{nx}x1', a) + ('' if ok else ' {shared axis not confirmed}')
            if d['kind'] == 'MAP':
                (_axis(t, ref, 'x', Ly['x'][0], ny, Ly['x'][1], ref.axes[refs[1]]['cm']) if Ly else _index_axis(t, 'x', ny))
                (_axis(t, ref, 'y', Lx['x'][0], nx, Lx['x'][1], ref.axes[refs[0]]['cm']) if Lx else _index_axis(t, 'y', nx))
                _z(t, ref, a, nx, ny, zdt, d['cm'])
            else:
                (_axis(t, ref, 'x', Lx['x'][0], nx, Lx['x'][1], ref.axes[refs[0]]['cm']) if Lx else _index_axis(t, 'x', nx))
                _index_axis(t, 'y', 1, ''); _z(t, ref, a, 1, nx, zdt, d['cm'])
        elif d['kind'] == 'VAL_BLK':
            cnt = d['len'] // SZ[zdt]; cols = 16 if cnt > 16 and cnt % 16 == 0 else cnt; rows = cnt // cols
            tt.text = title(f'{cols}x{rows}' if rows > 1 else f'{cnt}x1', a)
            _index_axis(t, 'x', cols); _index_axis(t, 'y', rows); _z(t, ref, a, rows, cols, zdt, d['cm'])
        elif d['kind'] == 'AXIS_PTS':
            cnt = L['x'][2]; tt.text = title(f'{cnt}x1', L['x'][0]) + ' {shared axis}'
            _index_axis(t, 'x', cnt); _index_axis(t, 'y', 1, ''); _z(t, ref, L['x'][0], 1, cnt, L['x'][1], d['cm'])
        de = ET.Element('description'); de.text = desc; t.insert(1, de)
        for x in range(z0, z1): xocc_z[x] = n
        if d['kind'] in ('MAP', 'CURVE') and not d['shared'] and L:
            for k_ax in ('x', 'y'):
                if k_ax in L:
                    ax_a, ax_dt, ax_n = L[k_ax]
                    for x in range(ax_a, ax_a + ax_n * SZ[ax_dt]): xocc_ax.setdefault(x, n)
        els.append(t); stats[d['kind']] += 1; notes['status'][n] = 'added'
    first_const = next((i for i, el in enumerate(list(root)) if el.tag == 'XDFCONSTANT'), len(root))
    tabs = [e for e in els if e.tag == 'XDFTABLE']
    for i, e in enumerate(tabs): root.insert(first_const + i, e)
    for e in els:
        if e.tag == 'XDFCONSTANT': root.append(e)
    # Prune unused categories from header
    used_cats = {int(cm.get('category')) for cm in root.iter('CATEGORYMEM') if cm.get('category')}
    for c_el in list(hdr.findall('CATEGORY')):
        if (int(c_el.get('index'), 16) + 1) not in used_cats:
            hdr.remove(c_el)
    if base_xdf and version:
        for tag in ('deftitle', 'description'):
            el = hdr.find(tag)
            if el is not None and el.text:
                el.text = re.sub(r'\bv\d+\.\d+\b', f'v{version}', el.text, count=1)
    elif base_xdf:
        dt = hdr.find('deftitle')
        if dt is not None and 'edc17_locator' not in (dt.text or ''):
            dt.text = (dt.text or '') + ' + edc17_locator'
        ds = hdr.find('description')
        if ds is not None and 'Extended by edc17_locator' not in (ds.text or ''):
            ds.text = (ds.text or '') + ' Extended by edc17_locator: added entries state their confidence tier. Verify before editing.'
    ET.indent(tree, space='  ')
    stamp = time.strftime('%m/%d/%Y %H:%M:%S')
    xml_body = ET.tostring(root, encoding='unicode')
    with open(out_path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {stamp} -->\n')
        fh.write(xml_body)
        fh.write('\n')
    return stats, notes
