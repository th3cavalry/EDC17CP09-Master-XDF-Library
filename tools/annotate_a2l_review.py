#!/usr/bin/env python3
"""Record the outcome of a cross-check against an independently produced A2L, without overwriting our own evidence.

Three things happen here, and only these:
  * name     - a legacy entry that had no Bosch symbol gets one, where the other analysis places a symbol on exactly
               the same bytes. This adds information and contradicts nothing.
  * note     - the two analyses put different symbols on the same bytes. Both readings are recorded in the
               description and the entry keeps its existing tier; whoever has the A2L decides.
  * precision- an equation that was rounded is replaced by the exact conversion, same quantity and unit.

Usage: annotate_a2l_review.py XDF_FILE OUT_FILE REVIEW_JSON SW
"""
import json, re, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path


def load(p):
    return ET.fromstring(Path(p).read_text(encoding='utf-8'))


def write(root, path):
    ET.indent(root, space='  ')
    with open(path, 'w', encoding='ascii', errors='xmlcharrefreplace', newline='\n') as fh:
        fh.write(f'<!-- Written {time.strftime("%m/%d/%Y %H:%M:%S")} -->\n')
        fh.write(ET.tostring(root, encoding='unicode'))
        fh.write('\n')


def entry_at(root, addr):
    """The entry whose own data (not a shared axis) lives at this address."""
    for e in root:
        z = e.find("XDFAXIS[@id='z']/EMBEDDEDDATA")
        m = z if z is not None else e.find('EMBEDDEDDATA')
        if m is not None and m.get('mmedaddress') and int(m.get('mmedaddress'), 16) == addr:
            return e
    return None


def main(xdf_path, out_path, review_path, sw):
    root = load(xdf_path)
    spec = json.loads(Path(review_path).read_text()).get(sw, {})
    log = []

    for item in spec.get('name', []):
        e = entry_at(root, int(item['addr'], 16))
        if e is None:
            log.append(('name', item['addr'], 'no entry at this address'))
            continue
        d = e.find('description')
        if 'Symbol:' in (d.text or ''):
            log.append(('name', item['addr'], 'already carries a symbol'))
            continue
        d.text = (f"Symbol: {item['symbol']} | Confidence: {item['tier']} -- " + (d.text or '').strip()
                  + f" Bosch symbol supplied by {spec['source']}, which places {item['symbol']} on exactly these"
                    f" bytes (class {item['cls']}); the placement itself was already in this library.")
        log.append(('name', item['addr'], f"named {item['symbol']}"))

    for item in spec.get('note', []):
        e = entry_at(root, int(item['addr'], 16))
        if e is None:
            log.append(('note', item['addr'], 'no entry at this address'))
            continue
        d = e.find('description')
        if item['their_symbol'] in (d.text or ''):
            log.append(('note', item['addr'], 'already noted'))
            continue
        d.text = ((d.text or '').strip()
                  + f" Open question: {spec['source']} reads these bytes as {item['their_symbol']}"
                    f" (class {item['cls']}) rather than the symbol above. {item['comment']}"
                    ' Both readings are recorded; this entry keeps the symbol its own evidence supports.')
        log.append(('note', item['addr'], f"flagged against {item['their_symbol']}"))

    for item in spec.get('precision', []):
        n = 0
        for e in root.iter():
            if e.tag != 'MATH' or e.get('equation') != item['from']:
                continue
            e.set('equation', item['to'])
            n += 1
        log.append(('precision', item['from'], f"replaced in {n} place(s) with {item['to']}"))

    write(root, out_path)
    return log


if __name__ == '__main__':
    for row in main(*sys.argv[1:5]):
        print('  ', *row)
