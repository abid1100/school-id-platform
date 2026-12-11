"""Canonical JSON and digest helpers for the synthetic print rehearsal.

These helpers never authorize printing. They only produce and verify immutable
metadata so a stale approval cannot cover a changed binding.
"""
import hashlib
import hmac
import json

from django.conf import settings


SELECTION_SCHEMA = 'schoolid.printjob.selection.v1'
PAYLOAD_SCHEMA = 'schoolid.printjob.payload.v1'
PRINT_JOB_SCHEMA = 'schoolid.printjob.v1'
SIGNATURE_DOMAIN = 'schoolid.printjob.v1'
SIGNATURE_PREFIX = 'hmac-sha256:'


def canonical_bytes(value) -> bytes:
    """UTF-8, keys sorted, separators ',' and ':' and no trailing newline."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=False,
        allow_nan=False,
    ).encode('utf-8')


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_sha256(value) -> str:
    return sha256_bytes(canonical_bytes(value))


def form_content_sha256(revision) -> str:
    """Digest over exactly the printable current ID form fields."""
    fields = {
        'printed_name': revision.printed_name,
        'guardian_name': revision.guardian_name,
        'address': revision.address,
        'id_consent': revision.id_consent,
        'notice_version': revision.notice_version,
    }
    return json_sha256(fields)


def signature_for(payload_sha256: str) -> str:
    digest = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        (SIGNATURE_DOMAIN + '\n' + payload_sha256).encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    return SIGNATURE_PREFIX + digest


def signed_document(payload) -> dict:
    payload_sha256 = json_sha256(payload)
    return {
        'schema': PRINT_JOB_SCHEMA,
        'payload': payload,
        'payload_sha256': payload_sha256,
        'signature': signature_for(payload_sha256),
        'signature_algorithm': 'HMAC-SHA256',
        'signature_domain': SIGNATURE_DOMAIN,
        'verification': {
            'server_endpoint': '/print/jobs/<job_id>/verify/',
            'offline_integrity': 'sha256 over the canonical payload JSON',
        },
    }


def signature_is_valid(payload, signature) -> bool:
    return isinstance(signature, str) and signature == signature_for(json_sha256(payload))