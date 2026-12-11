"""Build the fixed synthetic fixture only. No application, arguments for data, or I/O services."""
from pathlib import Path
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).resolve().parents[2] / 'docs/build-1128/print-calibration/duplex-proof.pdf'
INK = HexColor('#182C3B')
ACCENT = HexColor('#24625F')
WARNING = 'CALIBRATION ONLY / NOT VALID ID'
W, H = 85.6, 54  # mm, measured from top-left throughout


def line(c, x, y, xx, yy):
    c.line(x * mm, (297-y) * mm, xx * mm, (297-yy) * mm)


def text(c, x, y, words, size, font='Helvetica', centered=False):
    c.setFont(font, size)
    draw = c.drawCentredString if centered else c.drawString
    draw(x * mm, (297-y) * mm, words)


def corner(c, x, y, kind):
    # Four distinct silhouettes; reflect their positions, never the type.
    c.setFillColor(INK)
    if kind == 'square':
        c.rect((x-1.2)*mm, (297-y-1.2)*mm, 2.4*mm, 2.4*mm, fill=1, stroke=0)
    elif kind == 'ring':
        c.circle(x*mm, (297-y)*mm, 1.2*mm)
    elif kind == 'bars':
        for dx in (-0.7, 0.7):
            line(c, x+dx, y-1.2, x+dx, y+1.2)
    else:
        line(c, x-1.2, y, x+1.2, y)
        line(c, x, y-1.2, x, y+1.2)


def draw_card(c, sheet, row, front_col, back, serial):
    col = 1-front_col if back else front_col
    x, y = 17+90.4*col, 9.5+56*row
    cx = x+W/2
    c.setLineWidth(0.45)
    c.setStrokeColor(INK)
    c.rect(x*mm, (297-y-H)*mm, W*mm, H*mm)
    for (offset, dy, kind) in [(4, 4, 'square'), (W-4, 4, 'ring'),
                                (4, H-4, 'bars'), (W-4, H-4, 'plus')]:
        corner(c, x+(W-offset if back else offset), y+dy, kind)
    c.setFillColor(ACCENT)
    side = 'BACK' if back else 'FRONT'
    text(c, cx, y+10, f'SYNTHETIC    /    SHEET {sheet:02}    /    {side}', 8, 'Helvetica-Bold', True)
    c.setFillColor(INK)
    text(c, cx, y+25, f'CAL-{serial:02}', 29, 'Helvetica-Bold', True)
    text(c, cx, y+32, f'PAIR KEY   /   FRONT ROW {row+1}  -  COL {front_col+1}', 8, centered=True)
    c.setFillColor(INK)
    c.rect((x+9)*mm, (297-y-45)*mm, (W-18)*mm, 7*mm, fill=1, stroke=0)
    c.setFillColor(white)
    text(c, cx, y+42.7, WARNING, 10, 'Helvetica-Bold', True)


def frame(c, sheet, side):
    c.setFillColor(INK)
    c.setStrokeColor(INK)
    c.setLineWidth(0.55)
    text(c, 17, 6.5, WARNING, 9, 'Helvetica-Bold')
    text(c, 125, 6.5, f'SHEET {sheet:02}  /  {side}  /  TOP', 9, 'Helvetica-Bold')
    # Horizontal and vertical 50-mm scales, tick centers at both endpoints.
    line(c, 17, 291, 67, 291)
    line(c, 8, 12, 8, 62)
    for d in range(0, 51, 10):
        line(c, 17+d, 289.9, 17+d, 292.1)
        line(c, 6.9, 12+d, 9.1, 12+d)
    text(c, 70, 292, 'X / Y  50 mm    |    A4    /    100%    /    LONG EDGE', 8)


def generate(destination):
    c = Canvas(destination, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle('CALIBRATION ONLY / NOT VALID ID - A4 long-edge duplex')
    c.setAuthor('Offline synthetic QA')
    c.setViewerPreference('PrintScaling', 'None')
    c.setViewerPreference('Duplex', 'DuplexFlipLongEdge')
    for sheet, count in [(1, 10), (2, 3)]:
        for back in (False, True):
            frame(c, sheet, 'BACK' if back else 'FRONT')
            for i in range(count):
                row, front_col = divmod(i, 2)
                draw_card(c, sheet, row, front_col, back, 10*(sheet-1)+i+1)
            c.showPage()
    c.save()


if __name__ == '__main__':
    OUT.parent.mkdir(parents=True, exist_ok=True)
    generate(str(OUT))
    print(OUT)
