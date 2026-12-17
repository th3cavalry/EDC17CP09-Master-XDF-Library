#!/usr/bin/env python3
"""Give the PT1/DT1 filter time constants their real conversion instead of passing the raw integer through.

Bosch stores these constants reciprocally: the A2L COMPU_METHOD is a RAT_FUNC of the form internal = c/(e*physical),
so physical = (c/e)/internal, and c/e is 2**32/1e6 = 4294.967296 for a 32-bit parameter and 2**24/1e6 = 16.777216 for
a 16-bit one. Where the locator could not resolve a conversion it left the equation as a bare `X`, which reads these
as tens of thousands of seconds -- 42950 s instead of 100 ms.

The evidence for the rule is an independently produced A2L that covers 14 of these symbols: 12 use TimeDelay_s
(32-bit) and 2 use TimeDelay_s_2 (16-bit), and every one of them is a PT1 or DT1 filter constant. Read back across the
21 stock calibrations, 93% of the 32-bit values then land between 0.5 ms and 60 s and almost all are round to three
decimal places, which a wrong conversion would not produce.

Only 32-bit entries are rewritten here, plus any 16-bit entry named in --known. For 16-bit the A2L offers two
candidate methods -- the reciprocal TimeDelay_s_2 and a linear TimeDelay_s_Lin_16 -- and the stock values do not
separate them, so the rest are left alone with a note in the description instead of a guess.

Usage: fix_time_constants.py XDF_DIR OUT_DIR [--known tools/external_a2l_time.json] [--dry-run]
"""
import argparse, json, re, time
import xml.etree.ElementTree as ET
from pathlib import Path

FILTER_NAME = re.compile(r'(PT1|DT1|PT2|\.T1_|_T1$|T1_C$)')
# unit -> (32-bit numerator, 16-bit numerator); seconds scaled by 1000 for a field displayed in ms
NUMERATOR = {'s': ('4294.967296', '16.777216'), 'ms': ('4294967.296', '16777.216')}
NOTE_FIXED = (' Conversion corrected: this is a Bosch reciprocal time constant (physical = {num} / raw), not the raw'
              ' integer the equation previously passed through. The rule comes from an independent A2L that names'
              ' this conversion for 14 symbols of this kind; it is not bench-validated.')
NOTE_FLAG = (' Open question: the equation here passes the raw integer through, which for a filter time constant is'
             ' almost certainly wrong. For a 16-bit parameter the A2L offers both a reciprocal conversion'
             ' (16.777216 / raw) and a linear one (raw * 0.00015259254738) and the stock values do not distinguish'
             ' them, so it is left unconverted rather than guessed.')


def load(p):
    t = Path(p).read_text(encoding='utf-8')
    return ET.fromstring(t[t.index('\n') + 1:])


def write(root, path):
    ET.indent(root, space='  ')
    with open(path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n')
        fh.write(ET.tostring(root, encoding='unicode'))
        fh.write('\n')


def parts(e):
    """-> (symbol, units element, math element, embeddeddata, description element) for the value side of an entry."""
    d = e.find('description')
    sym = (re.search(r'Symbol:\s*([A-Za-z0-9_.\[\]]+)', d.text or '') if d is not None and d.text else None)
    if e.tag == 'XDFCONSTANT':
        return (sym.group(1) if sym else None), e.find('units'), e.find('MATH'), e.find('EMBEDDEDDATA'), d
    if e.tag == 'XDFTABLE':
        ax = e.find("XDFAXIS[@id='z']")
        if ax is None:
            return None, None, None, None, None
        return (sym.group(1) if sym else None), ax.find('units'), ax.find('MATH'), ax.find('EMBEDDEDDATA'), d
    return None, None, None, None, None


def fix(root, known):
    fixed, flagged = [], []
    for e in root:
        sym, units, math, data, desc = parts(e)
        if not sym or units is None or math is None or data is None:
            continue
        if math.get('equation') != 'X':
            continue
        unit = (units.text or '').strip()
        if unit not in NUMERATOR or not FILTER_NAME.search(sym):
            continue
        bits = int(data.get('mmedelementsizebits') or 16)
        n32, n16 = NUMERATOR[unit]
        if bits == 32:
            num = n32
        elif sym in known:
            num = n16
        else:
            if desc is not None and 'Open question: the equation here' not in (desc.text or ''):
                desc.text = (desc.text or '').rstrip() + NOTE_FLAG
            flagged.append(sym)
            continue
        math.set('equation', f'{num}/X')
        if desc is not None and 'Conversion corrected' not in (desc.text or ''):
            desc.text = (desc.text or '').rstrip() + NOTE_FIXED.format(num=num)
        fixed.append((sym, bits, unit, num))
    return fixed, flagged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('xdf_dir')
    ap.add_argument('out_dir')
    ap.add_argument('--known', default=None, help='JSON list of 16-bit symbols whose reciprocal conversion is known')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    known = set(json.loads(Path(a.known).read_text())) if a.known else set()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tf = tg = 0
    for p in sorted(Path(a.xdf_dir).glob('*.xdf')):
        root = load(p)
        fixed, flagged = fix(root, known)
        tf += len(fixed)
        tg += len(flagged)
        if not a.dry_run:
            write(root, out / p.name)
        print(f'{p.name[:58]:60s} corrected {len(fixed):4d}  flagged {len(flagged):3d}')
    print(f'\ntotal: {tf} equations corrected, {tg} flagged for review')


if __name__ == '__main__':
    main()
