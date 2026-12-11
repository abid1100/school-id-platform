"""The normalized {id, time_ms} list is also the future calibrated EXIF adapter boundary."""
import csv
import io
import json
import re

from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.http import HttpResponse

MAX_BYTES = 32 * 1024
MAX_FRAMES = 300
MAX_TIME_MS = (1 << 53) - 1
ID_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
SHA256_PATTERN = re.compile(r'[0-9a-f]{64}')


class ManifestError(ValueError):
    pass


class ManifestUploadLimit:
    """Limit this one multipart endpoint before CSRF parses POST; no disk upload handler."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method != 'POST' or request.resolver_match.view_name != 'shoot:studio_session':
            return None
        try:
            length = int(request.META.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if not 0 < length <= MAX_BYTES + 8192:
            return HttpResponse('Synthetic rehearsal: manifest request too large or missing its length.', status=413)
        request.upload_handlers = [MemoryFileUploadHandler(request)]
        return None


def _json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError('Duplicate fields are not allowed.')
        result[key] = value
    return result


def _csv_rows(text):
    reader = csv.reader(io.StringIO(text, newline=''), strict=True)
    if next(reader, None) != ['id', 'time_ms']:
        raise ManifestError('CSV must start with the header id,time_ms.')
    for row in reader:
        if len(row) != 2:
            raise ManifestError('Each CSV row must have exactly two fields.')
        key, timestamp = row
        if timestamp and not re.fullmatch(r'[0-9]{1,16}', timestamp):
            raise ManifestError('Use nonnegative integer milliseconds, or leave an unavailable time blank.')
        yield {'id': key, 'time_ms': int(timestamp) if timestamp else None}


def parse_manifest(content, file_format, session_pk=None):
    """Read bounded synthetic metadata; never open, resolve, or store an image path."""
    if len(content) > MAX_BYTES:
        raise ManifestError('The manifest must be at most 32 KiB.')
    try:
        text = content.decode('utf-8-sig')
        if file_format == 'csv':
            rows = _csv_rows(text)
        elif file_format == 'json':
            rows = json.loads(text, object_pairs_hook=_json_fields)
            reviewed=isinstance(rows,dict)
            if reviewed:
                if set(rows)!={'schema','session','frames'} or rows['schema']!='studio.review.v1' or type(rows['session']) is not int or rows['session']!=session_pk:
                    raise ManifestError('Review is not bound to this session.')
                rows=rows['frames']
            if not isinstance(rows, list):
                raise ManifestError('JSON must be a list of frame records.')
        else:
            raise ManifestError('Choose CSV or JSON.')
        frames, seen = [], set()
        for row in rows:
            if len(frames) == MAX_FRAMES:
                raise ManifestError('Use at most 300 frame records.')
            is_review=file_format=='json' and reviewed
            allowed = {'id','time_ms','set','sha256'} if is_review else {'id','time_ms','sha256'}
            if is_review and (not isinstance(row,dict) or set(row)-allowed or 'set' not in row or (row['set'] is not None and (type(row['set']) is not int or not 1<=row['set']<=MAX_FRAMES)) or (row['set'] is None and row['time_ms'] is not None)):
                raise ManifestError('Invalid reviewed set or hold.')
            if not isinstance(row, dict) or row.keys() - allowed:
                raise ManifestError('Each record must contain only id and optional time_ms or sha256.')
            key, timestamp = row.get('id'), row.get('time_ms')
            if not isinstance(key, str) or not ID_PATTERN.fullmatch(key):
                raise ManifestError('Use opaque IDs: 1–64 letters, digits, underscores or hyphens, beginning with a letter or digit.')
            if key in seen:
                raise ManifestError('Duplicate frame IDs are not allowed.')
            if timestamp is not None and (type(timestamp) is not int or not 0 <= timestamp <= MAX_TIME_MS):
                raise ManifestError('Use nonnegative integer milliseconds in range, or mark the time as missing.')
            frames.append({'id': key, 'time_ms': timestamp})
            if is_review: frames[-1]['set']=row['set']
            if 'sha256' in row:
                if not isinstance(row['sha256'],str) or not re.fullmatch(r'[0-9a-f]{64}',row['sha256']):
                    raise ManifestError('Invalid image digest.')
                frames[-1]['sha256']=row['sha256']
            seen.add(key)
        return frames
    except ManifestError:
        raise
    except (UnicodeDecodeError, ValueError, csv.Error, RecursionError) as exc:
        raise ManifestError('Use well-formed UTF-8 CSV or JSON.') from exc
