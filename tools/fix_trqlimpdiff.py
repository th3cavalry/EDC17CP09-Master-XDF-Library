#!/usr/bin/env python3
"""Relabel the exhaust-backpressure torque limiter that older releases mislabelled as ETCtl_qPoI1Min_MAP.

Evidence: in the N57 builds the 13x8 (or 11x8 on twin-turbo) map identified as ETCtl_qPoI1Min_MAP (post-injection
minimum quantity, mg/hub) is really EngDem_trqLimPDiff_MAP (torque limit from exhaust backpressure, Nm):
  * same table shape and axis layout as EngDem_trqLimPDiff_MAP in SW1037397456 and the M57TU2 builds;
  * a stock file opened in WinOLS shows exactly 10x the value we displayed (59.5 -> 595 Nm), axis values 2x / 50x
    different (1350..1900 hPa rows, 2500..4800 rpm columns).
Only the title, description, units and the three axis equations change; addresses and data layout are untouched.

Usage: fix_trqlimpdiff.py IN.xdf OUT.xdf
"""
import re, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

TITLE = 'Engine Demand - Torque Limit by Exhaust Backpressure'
DESC = ('Maximum engine torque (Nm) as a function of engine speed (rpm) and exhaust backpressure (hPa). '
        '(Bosch A2L: EngDem_trqLimPDiff_MAP, function EngDem_TrqLimCoord; A2L text: "Begrenzungsmoment aufgrund Abgasgegendruck"). '
        '[edc17_locator: relabelled (previously identified as ETCtl_qPoI1Min_MAP; table shape and axis layout match '
        'EngDem_trqLimPDiff_MAP in SW1037397456, and a stock file viewed in WinOLS shows Nm / rpm / hPa values at this address). '
        'Verify before editing.]')
EXPECT = {'x': ('mg/hub', 'X*0.01'), 'y': ('rpm', 'X*0.5'), 'z': ('mg/inj', 'X*0.01')}
NEW = {'x': ('rpm', '1', 'X*0.5'), 'y': ('hPa', '1', 'X'), 'z': ('Nm', '1', 'X*0.1')}


def fix(src: Path, dst: Path):
    root = ET.fromstring(src.read_text(encoding='utf-8')); done = []
    for e in root.findall('XDFTABLE'):
        d = (e.find('description').text or '')
        if 'Bosch A2L: ETCtl_qPoI1Min_MAP,' not in d: continue
        axes = {a.get('id'): a for a in e.findall('XDFAXIS')}
        ok = all(axes[k].find('units').text == u and axes[k].find('MATH').get('equation') == q for k, (u, q) in EXPECT.items())
        z = axes['z'].find('EMBEDDEDDATA')
        dims = f"{z.get('mmedrowcount')}x{z.get('mmedcolcount')}"
        if not ok or dims not in ('13x8', '11x8'):
            print('  skipped (unexpected layout):', e.find('title').text); continue
        addr = z.get('mmedaddress')
        e.find('title').text = f'{TITLE} ({dims}) [{addr}]'
        e.find('description').text = DESC
        for k, (u, dec, eq) in NEW.items():
            axes[k].find('units').text = u; axes[k].find('decimalpl').text = dec; axes[k].find('MATH').set('equation', eq)
        done.append((addr, dims))
    ET.indent(root, space='  ')
    with open(dst, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n'); fh.write(ET.tostring(root, encoding='unicode')); fh.write('\n')
    return done


if __name__ == '__main__':
    r = fix(Path(sys.argv[1]), Path(sys.argv[2])); print('relabelled:', r or 'nothing to do')
