"""Inspect final PDF bytes using a fixed independent slot oracle (no generator import)."""
import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path

import pdfplumber
import pypdf
import pypdfium2 as pdfium

PT = 72 / 25.4
ROOT = Path(__file__).resolve().parents[2] / 'docs/build-1128/print-calibration'
EXPECTED = (
    (1, 2, 3, 4, 5, 6, 7, 8, 9, 10),
    (2, 1, 4, 3, 6, 5, 8, 7, 10, 9),
    (11, 12, 13, None, None, None, None, None, None, None),
    (12, 11, None, 13, None, None, None, None, None, None),
)
WARNING = 'CALIBRATION ONLY / NOT VALID ID'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inspect_page(index, page, physical, pixels):
    label = f'page {index+1}'
    dims = [float(physical.mediabox.width)/PT, float(physical.mediabox.height)/PT]
    for box in (physical.mediabox, physical.cropbox):
        require(all(abs(float(v)/PT-target) < .001 for v, target in zip(box, (0, 0, 210, 297))), f'{label}: not full portrait A4')
    require(physical.rotation == 0 and physical.user_unit == 1, f'{label}: transformed page')
    side = ('FRONT', 'BACK')[index % 2]
    header = page.crop((0, 0, page.width, 8.5*PT)).extract_text()
    require(WARNING in header and f'SHEET {index//2+1:02} / {side} / TOP' in header, f'{label}: wrong page order/header')
    slots, centers = [], {}
    # Verify printed vector geometry, not just the adjacent scale legend.
    def coords(shape):
        return tuple(round(shape[k]/PT, 2) for k in ('x0', 'top', 'x1', 'bottom'))
    lines = {coords(s) for s in page.lines}
    require({(17,291,67,291), (8,12,8,62)} <= lines, f'{label}: missing 50 mm ruler')
    trims = {coords(s) for s in page.rects if s['stroke']}
    words = page.extract_words()
    for i, num in enumerate(EXPECTED[index]):
        r, col = divmod(i, 2)
        if not col:
            slots.append([])
        context = f'{label} row {r+1} col {col+1}'
        x, y = (17, 107.4)[col], (9.5, 65.5, 121.5, 177.5, 233.5)[r]
        bounds = (x, y, x+85.6, y+54)
        cell = page.within_bbox(tuple(v*PT for v in bounds))
        ids = [w for w in cell.extract_words() if w['text'].startswith('CAL-')]
        expected = None if num is None else f'CAL-{num:02}'
        actual = ','.join(w['text'] for w in ids) or None
        require(actual == expected, f'{context}: expected {expected}, found {actual}')
        slots[-1].append(actual)
        if not num:
            # Entire unused trim including its boundary; picks up even unlabelled artwork.
            region = pixels.crop(tuple(round(v*PT*2) for v in (x-.3,y-.3,x+85.9,y+54.3)))
            require(region.getextrema() == (255, 255), f'{context}: unused slot contains ink')
            continue
        require(tuple(round(v, 2) for v in bounds) in trims, f'{context}: missing nominal trim')
        require(WARNING in cell.extract_text() and side in cell.extract_text(), f'{context}: warning/side missing')
        w = ids[0]
        centers[actual] = [round((w[a]+w[b])/(2*PT), 3) for a,b in [('x0','x1'), ('top','bottom')]]
    require(sum(w['text'].startswith('CAL-') for w in words) == len(centers), f'{label}: extra identifiers outside trim')
    return {'page': index+1, 'side': side, 'media_mm': [round(v, 5) for v in dims],
            'populated': len(centers), 'blank_slots_checked': 10-len(centers), 'slots': slots,
            'extracted_id_centers_mm_top_left': centers}


def verify(data):
    physical = pypdf.PdfReader(BytesIO(data))
    require(len(physical.pages) == 4, 'expected 4 pages')
    report = []
    with pdfplumber.open(BytesIO(data)) as doc, pdfium.PdfDocument(data) as raster:
        for i, page in enumerate(doc.pages):
            rp = raster[i]
            bitmap = rp.render(scale=2)
            try:
                report.append(inspect_page(i, page, physical.pages[i], bitmap.to_pil().convert('L')))
            finally:
                bitmap.close()
                rp.close()
    return {'scope': 'synthetic PDF geometry only', 'release_authorized': False,
            'physical_test': 'NOT PERFORMED', 'sha256': hashlib.sha256(data).hexdigest(), 'pages': report}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('pdf', nargs='?', type=Path, default=ROOT/'duplex-proof.pdf')
    p.add_argument('--report', type=Path, help='Also write the verified JSON report here')
    args = p.parse_args()
    result = json.dumps(verify(args.pdf.read_bytes()), indent=2) + '\n'
    if args.report:
        args.report.write_text(result, encoding='utf-8')
    print(result, end='')
