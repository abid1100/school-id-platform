"""Read only the three Original clock fields in a JPEG APP1 TIFF ExifIFD."""
from datetime import datetime, timedelta
import re
import struct


class Held(ValueError):
    """Only constant, path-free reason codes may leave the reader."""


def _original_fields(tiff):
    order = {b'II': '<', b'MM': '>'}.get(tiff[:2])
    if not order:
        raise Held('invalid_metadata')

    def unpack(fmt, pos):
        return struct.unpack_from(order + fmt, tiff, pos)

    def fields(pos, wanted):
        count, = unpack('H', pos)
        if pos < 8 or pos + 6 + 12 * count > len(tiff):
            raise Held('invalid_metadata')
        result = {}
        for i in range(count):
            entry = pos + 2 + 12 * i
            tag, kind, size = unpack('HHI', entry)
            if tag in wanted:
                if tag in result:
                    raise Held('invalid_metadata')
                result[tag] = kind, size, entry + 8
        return result

    try:
        magic, root = unpack('HI', 2)
        if magic != 42:
            raise Held('invalid_metadata')
        pointer = fields(root, {0x8769}).get(0x8769)
        if pointer is None:
            return {}
        if pointer[:2] != (4, 1):
            raise Held('invalid_metadata')
        exif, = unpack('I', pointer[2])
        result = {}
        for tag, (kind, size, pos) in fields(exif, {0x9003, 0x9291, 0x9011}).items():
            if kind != 2 or not 1 <= size <= 64:
                raise Held('invalid_metadata')
            if size > 4:
                pos, = unpack('I', pos)
            raw = tiff[pos:pos + size]
            if len(raw) != size or not raw.endswith(b'\0'):
                raise Held('invalid_metadata')
            result[tag] = raw[:-1].decode('ascii').rstrip(' ')
        return result
    except (struct.error, UnicodeDecodeError):
        raise Held('invalid_metadata') from None


def jpeg_fields(data):
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise Held('invalid_jpeg')
    pos, result = 2, None
    while pos + 4 <= len(data) and data[pos] == 255:
        pos += 1
        while pos < len(data) and data[pos] == 255:
            pos += 1
        if pos + 3 > len(data):
            break
        marker = data[pos]
        size = int.from_bytes(data[pos+1:pos+3], 'big')
        end = pos + 1 + size
        if size < 2 or end > len(data):
            break
        if marker == 0xda:  # Start of scan; do not decode image pixels.
            return result or {}
        if marker == 0xe1 and data[pos+3:pos+9] == b'Exif\0\0':
            if result is not None:
                raise Held('invalid_metadata')
            result = _original_fields(data[pos+9:end])
        pos = end
    raise Held('invalid_jpeg')


def offset_minutes(text):
    if not re.fullmatch(r'[+-](?:0[0-9]|1[0-4]):[0-5][0-9]', text) or text == '-00:00':
        raise Held('invalid_metadata')
    minutes = int(text[1:3]) * 60 + int(text[4:])
    if minutes > 14 * 60:
        raise Held('invalid_metadata')
    return -minutes if text[0] == '-' else minutes


def capture_time(data, fallback, correction):
    fields = jpeg_fields(data)
    date = fields.get(0x9003)
    if not date:
        raise Held('missing_original')
    if not re.fullmatch(r'[0-9]{4}:[0-9]{2}:[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}', date):
        raise Held('invalid_metadata')
    try:
        delta = datetime.strptime(date, '%Y:%m:%d %H:%M:%S') - datetime(1970, 1, 1)
    except ValueError:
        raise Held('invalid_metadata') from None
    zone = fields.get(0x9011)
    if zone in (None, '', '   :'):  # EXIF's blank ±HH:MM placeholder, after trimming padding.
        zone = fallback
    if zone is None:
        raise Held('missing_timezone')
    minutes = offset_minutes(zone)
    fraction = fields.get(0x9291, '')
    if fraction and not re.fullmatch('[0-9]+', fraction):
        raise Held('invalid_metadata')
    if len(fraction) < 3:
        raise Held('coarse_time')  # The existing manifest cannot express intervals.
    ms = (delta - timedelta(minutes=minutes)) // timedelta(milliseconds=1) + int(fraction[:3]) + correction
    if not 0 <= ms < 2**53:
        raise Held('time_out_of_range')
    return ms, fraction[3:].rstrip('0')
