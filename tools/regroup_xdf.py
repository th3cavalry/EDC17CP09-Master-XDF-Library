#!/usr/bin/env python3
"""Make an EDC17CP09 XDF easier to navigate in TunerPro (stdlib only).

What it changes (addresses, scaling, axes and data definitions are never touched):
  * Categories: ~200 per-module "Bosch A2L (xxx)" folders -> ~30 functional groups.
  * Titles:     "<Readable name> (RxC) [0xADDR]"; no {tags}, no embedded raw symbols.
                Entries without an English translation keep their Bosch symbol as the name.
  * Descriptions: one consistent line "Symbol | Function | Confidence | notes", then the
                English text (if any), the original Bosch A2L text and value table.
  * Order:      items sorted by group, then maps/curves, shared axes, constants, then name.

Usage:  regroup_xdf.py IN.xdf OUT.xdf [--translations tools/a2l_translations_en.json]
Output uses the same TunerPro V5 1.70 file layout the repo's xdf_out.py writes.
"""
from __future__ import annotations
import argparse, collections, json, re, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

GROUPS = [
    "Driver demand & torque coordination", "Engine protection & limiters", "Torque monitoring (safety)",
    "Idle & speed governors", "Cruise control & vehicle speed", "Surge damping (ASD)",
    "Injection & fuel quantity", "Smoke limitation", "Injector drive & output stages",
    "Rail pressure & fuel supply", "Engine position, sync & combustion",
    "Boost pressure control", "Air control & airflow", "Turbo, throttle & air actuators", "EGR system",
    "Exhaust temp & lambda sensors", "DPF / particulate filter", "SCR / AdBlue",
    "Cooling, heating & A/C", "Glow plugs & starting", "Gearbox & transmission",
    "Sensors & inputs", "Oil & lubrication", "Operating mode & engine coordination",
    "CAN & vehicle communication", "Diagnostics, DTC & lamps", "ECU system & housekeeping",
    "Power management (legacy K / KF / KL / S)", "Legacy maps (non-A2L, verify)", "Other / unclassified",
]
G = {n: n for n in GROUPS}
A, B, C, D, E, F = GROUPS[0:6]; Gi, H, I, J, K = GROUPS[6:11]; L, M, N, O, P, Q, R = GROUPS[11:18]
S, T, U, V, W, AA, X, Y, Z, AB, AC, AD = GROUPS[18:30]
# NOTE order above: S=Cooling T=Glow U=Gearbox V=Sensors W=Oil AA=OpMode X=CAN Y=Diag Z=ECU AB=Power AC=Legacy AD=Other

# Symbol prefix (text before the first "_", case-insensitive) -> group.  Exact match first, then startswith rules.
PREFIX = {}
def _p(group, *names):
    for n in names: PREFIX[n.lower()] = group
_p(A, 'AccPed', 'APP', 'EngDem', 'CnvLead', 'CnvSet', 'CoPT', 'CoVM', 'CoVMD', 'CoETS', 'VMD', 'VMSI', 'PthSet',
   'EngTrqPtd', 'RngMod', 'PTODi', 'PT', 'PhyMod', 'ActMod', 'Mo', 'PTLo', 'CoVeh')
_p(B, 'EngPrt', 'EngM', 'Trq', 'LLim')
_p(D, 'HLSDem', 'ISC', 'GSHDem', 'DiaDem', 'AGSDem', 'SpdGov')
_p(E, 'CrCtl', 'VehV', 'VehMot', 'DiffIO', 'LiGov', 'StWhl', 'SIIO', 'ACCI', 'Veh')
_p(F, 'ASDdc', 'ASDrf')
_p(Gi, 'InjCrv', 'InjCtl', 'InjVlv', 'InjSys', 'InjUn', 'ZFC', 'FBC', 'TAA', 'EngReq')
_p(I, 'ETClb', 'ETCtl', 'ESC')
_p(J, 'MeUn', 'RailP', 'Rail', 'HPUn', 'PCV', 'PSPCtl', 'TCPrt', 'FlSys', 'FlFlt', 'FlFltDsP', 'FlFltUsP', 'FlFltHt')
_p(K, 'CmbChb', 'EngSpd')
_p(L, 'PCR', 'BoostP')
_p(M, 'AirCtl', 'AFS', 'Air', 'ASMod', 'HCUn', 'NSC', 'ACCmpr')
_p(N, 'ThrVlv', 'TrbCh', 'TrbChLP', 'VSwVlv', 'VSwCtl', 'BypDrv', 'ECBVlv', 'ECBVlvLP', 'BypEtk')
_p(P, 'Exh', 'ExhTMon', 'LSU', 'LSU0', 'DewDet', 'CoES')
_p(R, 'UDC', 'UDosVlv', 'UHC', 'UHtrPL', 'UHtrTnk', 'UPmpMot', 'URevVlv', 'DStgy')
_p(S, 'CEngDsT', 'Fan', 'FanCtl', 'FanOut1', 'EBxFan', 'WaHt', 'WaHtEl', 'ACCtl', 'ACComp', 'CoTemp', 'RadSht', 'CThmst',
   'TSDa', 'TECU', 'EnvT', 'CByVlv', 'Shtr', 'ShtrPWM')
_p(T, 'StSys', 'Strt', 'EngStA', 'T15', 'T50')
_p(U, 'Tra', 'Conv', 'Clth', 'Gbx', 'GbxNPos')
_p(V, 'BattU', 'BrkP', 'Brk', 'Adc', 'Dio', 'EnvP', 'FuelT', 'MRly', 'AltIO', 'PosMCDes', 'IBS', 'Ibs')
_p(W, 'Oil', 'OilPLmp', 'OilLvl', 'OilP', 'Lub')
_p(AA, 'CoEng', 'CoEOM', 'EngDa', 'Eng', 'EngICO', 'Epm_OpMode')
_p(X, 'Com', 'BusDiag', 'Layer', 'LayerDiag', 'edc2layer', 'Signals')
_p(Y, 'DFES', 'DFC', 'DINH', 'DDRC', 'DSCHED', 'ErrLmp', 'ErrLmpMIL', 'ErrLmpSVS', 'I15031', 'DSM', 'DSMAUX', 'DSMDur', 'CodVar')
_p(Z, 'PCBS', 'FlFCBS', 'GlbDa', 'Cpu', 'Reset', 'Calwup', 'SyC', 'DevLib', 'ATS', 'SSwtS')
_p(AB, 'K', 'KF', 'KL', 'S', 'CW')
STARTS = [('smklim', H), ('smk', H), ('moc', C), ('mof', C), ('epm', K), ('glw', T), ('iv', I), ('egr', O), ('pflt', Q),
          ('scr', R), ('inj', Gi), ('acc', S), ('ats', Z)]

# Old (1.x / 2.x) friendly category -> group, used when the symbol prefix is unknown.
OLDCAT = {
    'Injection system': Gi, 'Start of injection': Gi, 'Fuel quantity limitation': Gi, 'Torque to fuel quantity conversion': Gi,
    'Rail pressure': J, 'Fuel system': J, 'Boost pressure control': L, 'Boost pressure': L, 'Boost control diagnostic': L,
    'Air control': M, 'Air / Exhaust model': M, 'EGR system': O, 'DPF / Particulate filter': Q, 'SCR / AdBlue': R,
    'Smoke limitation': H, 'Engine torque request': A, 'Idle speed': D, 'Gearbox torque limiter': U,
    'Transmission / converter': U, 'Torque monitoring': C, 'Engine protection / limiters': B, 'Engine torque limiters': B,
    'Glow plug system': T, 'Glow plug': T, 'Startup / Ignition': T, 'Engine thermal / cooling': S, 'Cooling fan': S,
    'A/C & accessories': S, 'Vehicle speed / cruise': E, 'Operating mode (EOM)': AA,
    'Engine coordination / start-stop': AA, 'DTC / Diagnostics': Y, 'DTC / Diagnostics (DFES)': Y,
    'Sensor linearisation': V, 'Exhaust gas temperature': P, 'Legacy Maps (Non-A2L, Verify)': AC,
    'Vehicle coordination': A,
}

SYM_RE = re.compile(r'\(Bosch A2L(?: scalar)?: ([^,]+), (?:function|module) ([^;,)]*)')
TXT_RE = re.compile(r'A2L text: "(.*?)"\)', re.S)
TIER_RE = re.compile(r'\[edc17_locator: ([a-z\-]+)')
VAL_RE = re.compile(r'Values: (.*?)\. \[edc17_locator')
TITLE_RE = re.compile(r'^(.*?)(?: \[([A-Za-z][\w.]*)\])?(?: \((\d+x\d+)\))?(?: \[(0x[0-9A-Fa-f]+)\])?((?: \{[^}]*\})*)\s*$', re.S)
AXIS_RE = re.compile(r'^(.*)_([XY])_AXIS$')


MODS = {
    'AccPed': 'Accelerator Pedal', 'APP': 'Accelerator Pedal', 'EngDem': 'Engine Demand', 'EngPrt': 'Engine Protection',
    'CnvSet': 'Torque Conversion', 'CnvLead': 'Torque Conversion', 'PhyMod': 'Physical Model', 'PCR': 'Boost Control',
    'InjCrv': 'Injection', 'PFltLd': 'DPF Load', 'PFltRgn': 'DPF Regeneration', 'PFltPOp': 'DPF Operating Point',
    'EGRVlv': 'EGR Valve', 'EGRVlvLP': 'EGR Valve (LP)', 'ThrVlv': 'Throttle Valve', 'TrbCh': 'Turbocharger',
    'TrbChLP': 'Turbocharger (LP)', 'DStgy': 'Urea Dosing Strategy', 'SCRChk': 'SCR Check', 'SCRAd': 'SCR Adaptation',
    'SCRMod': 'SCR Model', 'SCRMon': 'SCR Monitor', 'SCRFFC': 'SCR Feed-Forward', 'SCRLdG': 'SCR Loading',
    'UDC': 'Urea Dosing Control', 'UHC': 'Urea Heater Control', 'UPmpMot': 'Urea Pump Motor', 'UDosVlv': 'Urea Dosing Valve',
    'URevVlv': 'Urea Reversing Valve', 'CrCtl': 'Cruise Control', 'VehV': 'Vehicle Speed', 'FanCtl': 'Fan Control',
    'GlwCtl': 'Glow Control', 'StSys': 'Start System', 'HLSDem': 'Idle Speed Demand', 'SmkLim': 'Smoke Limit',
    'RailP': 'Rail Pressure', 'IVCtl': 'Injector Valve Control', 'IVActr': 'Injector Actuator', 'IVAdj': 'Injector Adjustment',
    'AirCtl': 'Air Control', 'AFS': 'Airflow Sensor', 'BattU': 'Battery Voltage', 'BrkP': 'Brake Pressure',
    'CoEng': 'Engine Coordination', 'CoEOM': 'Operating Mode', 'EngDa': 'Engine Data', 'Epm': 'Engine Position',
    'LSU': 'Lambda Sensor', 'Exh': 'Exhaust', 'Tra': 'Transmission', 'Conv': 'Torque Converter', 'Clth': 'Clutch',
    'Com': 'CAN Communication', 'GlbDa': 'Global Data', 'FBC': 'Fuel Balancing Control', 'ZFC': 'Zero Fuel Calibration',
    'MeUn': 'Metering Unit', 'HPUn': 'High Pressure Pump', 'PCV': 'Pressure Control Valve', 'FlSys': 'Fuel System',
}
TYPES = {
    'trq': 'Torque', 'n': 'Speed', 't': 'Temperature', 'p': 'Pressure', 'r': 'Ratio', 'fac': 'Factor', 'ti': 'Time',
    'phi': 'Angle', 'ph': 'Angle', 'u': 'Voltage', 'i': 'Current', 'q': 'Quantity', 'm': 'Mass', 'dm': 'Mass Flow',
    'v': 'Velocity', 'st': 'State', 'swt': 'Switch', 'num': 'Count', 'ct': 'Counter', 'msk': 'Mask', 'dcyc': 'Duty Cycle',
    'rho': 'Density', 'eta': 'Efficiency', 'l': 'Length', 'a': 'Acceleration', 'd': 'Delta', 'dtrq': 'Torque Change',
    'dn': 'Speed Change', 'dr': 'Rate', 'dp': 'Pressure Change', 'dt': 'Temperature Change', 'dvol': 'Volume Flow',
    'vol': 'Volume', 'idx': 'Index', 'b': 'Flag',
}
ABBR = {
    'Lim': 'Limit', 'Max': 'Maximum', 'Min': 'Minimum', 'Cor': 'Correction', 'Thres': 'Threshold', 'Thresh': 'Threshold',
    'Dly': 'Delay', 'Del': 'Delay', 'Rmp': 'Ramp', 'Deb': 'Debounce', 'Dfl': 'Default', 'Neg': 'Negative', 'Pos': 'Positive',
    'Gov': 'Governor', 'Dem': 'Demand', 'Req': 'Request', 'Sel': 'Select', 'Ena': 'Enable', 'Hi': 'High', 'Lo': 'Low',
    'Bas': 'Base', 'Des': 'Desired', 'Ofs': 'Offset', 'Hys': 'Hysteresis', 'Strt': 'Start', 'Tmr': 'Timer', 'Avg': 'Average',
    'Sig': 'Signal', 'Val': 'Value', 'Err': 'Error', 'Diff': 'Difference', 'Trq': 'Torque', 'Spd': 'Speed', 'Temp': 'Temperature',
    'Cfg': 'Configuration', 'Cnv': 'Conversion', 'Tst': 'Test', 'Dig': 'Digital', 'Plaus': 'Plausibility', 'Pres': 'Pressure', 'Ctl': 'Control', 'Nrm': 'Normal', 'Msk': 'Mask', 'Rat': 'Ratio', 'Eng': 'Engine', 'Brk': 'Brake', 'Idl': 'Idle', 'Rst': 'Reset', 'Disbl': 'Disable', 'Ini': 'Init',
}
SUFFIX = {'CUR': 'Curve', 'GCUR': 'Curve', 'MAP': 'Map', 'GMAP': 'Map'}
_TOK = re.compile(r'[A-Z]+[0-9]*(?![a-z])|[A-Z][a-z]+[0-9]*|[a-z]+[0-9]*|[0-9]+')


def _tokens(txt):
    out = []
    for t in _TOK.findall(txt):
        base = t.rstrip('0123456789'); dig = t[len(base):]
        out.append((ABBR.get(base) or TYPES.get(base) or (base.capitalize() if base.islower() else base)) + dig if base else t)
    return out


def autoname(sym):
    """Mechanical, symbol-faithful expansion of the standard Bosch naming convention (never invents a function)."""
    if not sym or re.fullmatch(r'[A-Z0-9_.]+', sym): return None
    m = re.match(r'^([A-Za-z][A-Za-z0-9]*)_(.+)$', sym)
    if not m: return None
    mod, rest = m.groups()
    sm = re.search(r'_(C|CUR|MAP|CA|GCUR|GMAP)$', rest)
    suffix = SUFFIX.get(sm.group(1), '') if sm else ''
    if sm: rest = rest[:sm.start()]
    words = []
    for i, seg in enumerate(x for x in re.split(r'[_.]', rest) if x):
        r = re.match(r'^([a-z]+)([A-Z].*)$', seg)
        if r and r.group(1) in TYPES:
            words += [TYPES[r.group(1)]] + _tokens(r.group(2))
        elif seg.startswith('trq2q'):
            words += ['Torque-to-Fuel'] + _tokens(seg[5:])
        elif seg in TYPES:
            words.append(TYPES[seg])
        else:
            words += _tokens(seg[:1].upper() + seg[1:] if seg.islower() else seg)
    if not words: return None
    return f"{MODS.get(mod, mod)}: {' '.join(words)}" + (f' {suffix}' if suffix else '')


def group_for(sym, fn, oldcat):
    if oldcat and 'donor' in oldcat:
        return oldcat                      # keep the explicit "unverified donor" legacy groups as they are
    if sym:
        p = sym.split('_')[0].lower()
        if p in PREFIX: return PREFIX[p]
        for k, g in STARTS:
            if p.startswith(k): return g
        fp = (fn or '').split('_')[0].lower()
        if fp in PREFIX: return PREFIX[fp]
        for k, g in STARTS:
            if fp.startswith(k): return g
    if oldcat in OLDCAT: return OLDCAT[oldcat]
    m = re.match(r'Bosch A2L \((.*)\)$', oldcat or '')
    if m and m.group(1).lower() in PREFIX: return PREFIX[m.group(1).lower()]
    return AD if sym else AC


# Maps where an independent parser (EDCMasterHP, SW 1037550612) disagrees with our hand-made legacy label.
LIMITS = {}
SUSPECT = []
EXT_DISAGREE = {'0x1B3A12': 'Torque Close Loop Turbo', '0x180D82': 'Torque Unknown Limiter',
                '0x1B3904': 'Torque Open Loop Turbo', '0x1EA212': 'Torque Region Limiter'}


def _zaddr(e):
    for ax in e.findall('XDFAXIS'):
        ed = ax.find('EMBEDDEDDATA')
        if ax.get('id') == 'z' and ed is not None and ed.get('mmedaddress'): return int(ed.get('mmedaddress'), 16)


def _restore(root, hdr, oldcats, path, addrs):
    """Copy legacy tables (by Z address) from an older XDF, normalised to the current TunerPro V5 1.70 layout."""
    old = ET.fromstring(Path(path).read_text(encoding='utf-8'))
    ocat = {str(int(c.get('index'), 16) + 1): c.get('name') for c in old.find('XDFHEADER').findall('CATEGORY')}
    uid = max([int(e.get('uniqueid'), 16) for e in root if e.get('uniqueid')] + [0xFFF]) + 1
    done = []
    for e in old.findall('XDFTABLE'):
        za = _zaddr(e)
        if za is None or za not in addrs: continue
        name = ocat[e.find('CATEGORYMEM').get('category')]
        known = {c.get('name'): int(c.get('index'), 16) + 1 for c in hdr.findall('CATEGORY')}
        if name not in known:
            known[name] = len(known) + 1; ET.SubElement(hdr, 'CATEGORY', index=f'0x{known[name] - 1:X}', name=name)
        oldcats[str(known[name])] = name
        e.find('CATEGORYMEM').set('category', str(known[name]))
        e.set('uniqueid', f'0x{uid:X}'); uid += 1
        for ax in e.findall('XDFAXIS'):
            ed = ax.find('EMBEDDEDDATA')
            if ax.get('id') in ('x', 'y') and ed is not None and ed.get('mmedaddress'):
                ed.set('mmedmajorstridebits', ed.get('mmedelementsizebits'))
            m = ax.find('MATH')
            if m is not None and m.get('equation') == '0.000122 * X': m.set('equation', 'X*0.000122070312')
        de = e.find('description'); e.remove(de); e.insert(1, de)
        root.append(e); done.append(za)
    return done


def regroup(src: Path, dst: Path, tr: dict, version='v2.5', restore=None, keep_symbols=False):
    root = ET.fromstring(src.read_text(encoding='utf-8'))
    hdr = root.find('XDFHEADER')
    oldcats = {str(int(c.get('index'), 16) + 1): c.get('name') for c in hdr.findall('CATEGORY')}
    restored = set()
    if restore:
        n0 = len(list(root))
        got = _restore(root, hdr, oldcats, restore[0], {int(a, 16) for a in restore[1]})
        restored = {id(e) for e in list(root)[n0:]}
        print('restored from', Path(restore[0]).name, ':', [hex(a) for a in got])
    items = [e for e in root if e.tag in ('XDFTABLE', 'XDFCONSTANT')]
    stats = collections.Counter(); unmapped = collections.Counter(); recs = []
    for e in items:
        title = e.find('title').text or ''
        de = e.find('description'); desc = (de.text or '') if de is not None else ''
        cm = e.find('CATEGORYMEM'); oldcat = oldcats.get(cm.get('category')) if cm is not None else None
        ms = SYM_RE.search(desc); sym = fn = None
        trail = re.search(r' \[([A-Za-z][\w.]*)\]$', title)
        if trail: title = title[:trail.start()]
        mt = TITLE_RE.match(title); name, tsym, dims, addr, tags = mt.groups() if mt else (title, None, None, None, '')
        if ms: sym, fn = ms.group(1).strip(), ms.group(2).strip()
        else: sym = tsym or (trail.group(1) if trail else None)
        legacy_tag = None
        if id(e) in restored: legacy_tag, sym = sym, None
        grp = group_for(sym, fn, oldcat)
        if grp in (AD,) and sym: unmapped[sym.split('_')[0]] += 1
        en = tr.get(sym, {}) if sym else {}
        axis = '{shared axis}' in tags
        auto_named = False
        if en.get('title'): nm = en['title']
        elif axis and sym and AXIS_RE.match(sym):
            b, xy = AXIS_RE.match(sym).groups(); nm = f'Axis - {autoname(b + "_C") or b} ({xy})'
        elif sym and name.strip() == sym:
            nm = sym; auto = autoname(sym) if not axis else None
            if auto: nm = auto; auto_named = True
        else: nm = name.strip()
        if axis and not en.get('title') and not nm.startswith('Axis - '): nm = 'Axis - ' + nm
        new_title = nm + (f' [{sym}]' if keep_symbols and sym and nm != sym else '') + (f' ({dims})' if dims else '') + (f' [{addr}]' if addr else '')
        tier = (TIER_RE.search(desc) or [None, None])[1]
        copy_unc = 'copy order unconfirmed' in tags or 'identical copy exists nearby' in desc
        bits = []
        if sym: bits.append(f'Symbol: {sym}')
        if fn: bits.append(f'Function: {fn}')
        if tier: bits.append(f'Confidence: {tier}')
        if copy_unc: bits.append('order within identical copies unconfirmed')
        if axis: bits.append('shared axis')
        if auto_named: bits.append('name auto-expanded from symbol')
        if ms:  # auto-generated entry: rebuild a uniform description
            text = (en.get('desc') or '').strip()
            mtxt = TXT_RE.search(desc); mval = VAL_RE.search(desc)
            parts = [' | '.join(bits)]
            if text: parts.append(text)
            if mtxt and re.search(r'[A-Za-z0-9]', mtxt.group(1)): parts.append(f'Bosch A2L text: "{mtxt.group(1).strip()}"')
            if mval: parts.append(f'Values: {mval.group(1)}')
            parts.append('Verify before editing.')
            new_desc = ' | '.join(parts[:1]) + ' -- ' + ' '.join(parts[1:])
        else:  # legacy hand-made entry: keep its text, only drop a trailing [SYMBOL] from the title
            new_desc = desc
            if sym: new_desc = f'Symbol: {sym} | ' + desc
            if id(e) in restored:
                new_desc += (f' | Legacy symbol tag: {legacy_tag} (unverified; that symbol is already used by another map in this file).' if legacy_tag else '') + ' | Restored from an older release (dropped in v2.x). Unverified: an independent parser lists a map of this size at this address.'
        if addr and addr.upper().replace('0X', '0x') in EXT_DISAGREE:
            new_desc += f" | Cross-check: an independent parser (EDCMasterHP) labels this map '{EXT_DISAGREE[addr.upper().replace('0X', '0x')]}'. Our label may be wrong - verify against your stock read."
        if sym and sym in LIMITS and dims and not id(e) in restored:
            mm = re.match(r'(\d+)x(\d+)', dims)
            if mm:
                ra, ca = int(mm.group(1)), int(mm.group(2)); ly, lx = LIMITS[sym]
                # titles show cols x rows (x axis first); A2L limits are (rows, cols)
                if ra > lx or ca > ly:
                    new_desc += f' | Size check: SUSPECT - this table is {dims} (cols x rows) but the Bosch A2L allows at most {lx}x{ly} points for {sym}; the label may belong to a different map. Verify against your stock read.'
                    SUSPECT.append((sym, dims, addr))
        raw = 1 if (sym and (nm == sym or nm.startswith('Axis - ') or auto_named)) else 0   # untranslated entries sink to the bottom of each folder
        kind = raw * 3 + (2 if e.tag == 'XDFCONSTANT' else (1 if axis else 0))
        recs.append((GROUPS.index(grp) if grp in GROUPS else 99, grp, kind, new_title.lower(), e, new_title, new_desc))
        stats['_raw'] += raw and not auto_named; stats['_auto'] += auto_named
        stats[grp] += 1
    # rebuild categories in a logical order (known groups first, then any kept legacy donor groups)
    order = []
    for r in sorted(recs, key=lambda r: (r[0], r[1])):
        if r[1] not in order: order.append(r[1])
    for c in hdr.findall('CATEGORY'): hdr.remove(c)
    ids = {}
    for i, g in enumerate(order):
        ids[g] = i + 1; ET.SubElement(hdr, 'CATEGORY', index=f'0x{i:X}', name=g)
    # place CATEGORY elements right where they were (after REGION) -- append keeps header order valid since they were last
    for r in recs: root.remove(r[4])
    for gi, grp, kind, key, e, nt, nd in sorted(recs, key=lambda r: (r[0], r[1], r[2], r[3])):
        e.find('title').text = nt
        de = e.find('description')
        if de is not None: de.text = nd
        e.find('CATEGORYMEM').set('category', str(ids[grp])); e.find('CATEGORYMEM').set('index', '0')
        root.append(e)
    for tag in ('deftitle', 'description'):
        d = hdr.find(tag)
        if d is not None and d.text:
            d.text = re.sub(r' v\d+\.\d+', f' {version}', d.text, count=1) if tag == 'deftitle' else re.sub(r'v\d+\.\d+ calibration-only', f'{version} calibration-only', d.text, count=1)
            if tag == 'description': d.text += ' Folders, titles and descriptions reorganised by tools/regroup_xdf.py; addresses, axes and scaling are unchanged.'
    ET.indent(root, space='  ')
    body = ET.tostring(root, encoding='unicode')
    with open(dst, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n'); fh.write(body); fh.write('\n')
    return stats, unmapped, len(order)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', type=Path); ap.add_argument('dst', type=Path)
    ap.add_argument('--version', default='v2.5'); ap.add_argument('--keep-symbols', action='store_true')
    ap.add_argument('--restore', nargs='+', metavar=('OLD_XDF', 'ADDR'), help='copy legacy tables with these Z addresses from an older XDF')
    ap.add_argument('--translations', type=Path, default=Path(__file__).with_name('a2l_translations_en.json'))
    ap.add_argument('--limits', type=Path, default=Path(__file__).with_name('a2l_axis_limits.json'))
    a = ap.parse_args()
    if a.limits.exists(): LIMITS.update(json.loads(a.limits.read_text()))
    tr = json.loads(a.translations.read_text(encoding='utf-8')) if a.translations.exists() else {}
    st, un, n = regroup(a.src, a.dst, tr, a.version, (a.restore[0], a.restore[1:]) if a.restore else None, a.keep_symbols)
    raw = st.pop('_raw', 0); auto = st.pop('_auto', 0)
    print(f'{n} categories; {auto} names auto-expanded from the Bosch symbol; {raw} still show the raw symbol (legacy upper-case names)'); [print(f'{v:6d}  {k}') for k, v in st.most_common()]
    print(f'{len(SUSPECT)} tables flagged by the A2L size check')
    if un: print('unclassified symbol prefixes:', dict(un.most_common(40)))
