"""Make tiny synthetic non-face JPEGs for a single clock segment."""
import base64
import struct

# 16x16 solid tiles generated with ffmpeg's lavfi color source, no input media.
TILES = [
    '/9j/4AAQSkZJRgABAgAAAQABAAD//gAPTGF2YzYzLjEuMTAyAP/bAEMACAQEBAQEBQUFBQUFBgYGBgYGBgYGBgYGBgcHBwgICAcHBwYGBwcICAgICQkJCAgICAkJCgoKDAwLCw4ODhERFP/EAEwAAQEAAAAAAAAAAAAAAAAAAAAGAQEBAAAAAAAAAAAAAAAAAAAGBxABAAAAAAAAAAAAAAAAAAAAABEBAAAAAAAAAAAAAAAAAAAAAP/AABEIABAAEAMBIgACEQADEQD/2gAMAwEAAhEDEQA/AIsATX9//9k=',
    '/9j/4AAQSkZJRgABAgAAAQABAAD//gAPTGF2YzYzLjEuMTAyAP/bAEMACAQEBAQEBQUFBQUFBgYGBgYGBgYGBgYGBgcHBwgICAcHBwYGBwcICAgICQkJCAgICAkJCgoKDAwLCw4ODhERFP/EAEwAAQEAAAAAAAAAAAAAAAAAAAAHAQEBAAAAAAAAAAAAAAAAAAAFBxABAAAAAAAAAAAAAAAAAAAAABEBAAAAAAAAAAAAAAAAAAAAAP/AABEIABAAEAMBIgACEQADEQD/2gAMAwEAAhEDEQA/AI4Av4p//9k=',
]


def tile(date='1970:01:01 05:30:01', fraction='200', offset='+05:30', *, blue=False, endian='<'):
    """Build a real JPEG APP1 / TIFF ExifIFD. Omit a tag by passing None."""
    image = base64.b64decode(TILES[blue])
    fields = [(tag, value.encode('ascii') + b'\0') for tag, value in
              [(0x9003, date), (0x9011, offset), (0x9291, fraction)] if value is not None]
    pack = lambda fmt, *args: struct.pack(endian + fmt, *args)
    tiff = (b'II' if endian == '<' else b'MM') + pack('HI', 42, 8)

    tiff += pack('HHHIII', 1, 0x8769, 4, 1, 26, 0)
    entries, pool = b'', b''
    start = 26 + 2 + 12 * len(fields) + 4
    for tag, value in fields:
        entries += pack('HHI', tag, 2, len(value))
        if len(value) <= 4:
            entries += value.ljust(4, b'\0')
        else:
            entries += pack('I', start + len(pool))
            pool += value + b'\0' * (len(value) % 2)
    app = b'Exif\0\0' + tiff + pack('H', len(fields)) + entries + pack('I', 0) + pool
    return image[:2] + b'\xff\xe1' + struct.pack('>H', len(app) + 2) + app + image[2:]


def write_example(folder):
    """Caller supplies a fresh local scratch directory. Never overwrite a file."""
    for name, data in [('a.jpg', tile()), ('b.jpg', tile(blue=True)),
                       ('c.jpg', tile(fraction='300')), ('d.jpg', tile(offset=None))]:
        with (folder / name).open('xb') as stream:
            stream.write(data)
