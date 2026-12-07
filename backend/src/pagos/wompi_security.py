"""Sandbox signatures with narrowly bounded property sequences.

The general variable-property scheme does not bind field boundaries, so only
sequences whose ID boundary is unambiguous are accepted. Other sequences need a
retryable downstream policy. Sandbox contract variation may be rejected.
Timestamps must have ten digits (2001-09-09 through 2286-11-20 UTC); this is not
an event freshness check. Events are lookup triggers, not financial confirmation.
Browser return IDs are not authentication; reconcile with the private API.
"""
import hashlib
import hmac
import json
import re
from dataclasses import dataclass

_ID = re.compile(r"[0-9]+(?:-[0-9]+)+\Z")
_STATUSES = frozenset(('PENDING', 'APPROVED', 'DECLINED', 'ERROR', 'VOIDED'))
_PROPERTIES = (
    ('transaction.id',),
    ('transaction.status', 'transaction.id'),
    ('transaction.id', 'transaction.status', 'transaction.amount_in_cents'),
)
_SECRET = re.compile(r"test_(?:events|integrity)_[A-Za-z0-9]+\Z")
_HEX = re.compile(r"[0-9a-fA-F]{64}\Z")
MAX_EVENT_BYTES = 65536


def _secret(value: str, prefix: str) -> bool:
    return isinstance(value, str) and value.startswith(prefix) and bool(_SECRET.fullmatch(value))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _json(raw: bytes):
    try:
        return json.loads(raw, object_pairs_hook=_pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid number")))
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise ValueError("invalid JSON") from exc


async def read_event_body(chunks) -> bytes:
    """Read an async request stream without retaining more than the event limit."""
    body = bytearray()
    async for chunk in chunks:
        if not isinstance(chunk, bytes) or len(body) + len(chunk) > MAX_EVENT_BYTES:
            raise ValueError('invalid event body')
        body.extend(chunk)
    return bytes(body)


@dataclass(frozen=True)
class AuthenticatedEvent:
    transaction_id: str
    status: str | None
    amount_in_cents: int | None


def verify_event(body: bytes, events_secret: str, checksum: str | None = None) -> AuthenticatedEvent:
    """Authenticate an event; callers must bound the HTTP body while reading it.

    The returned fields are only a lookup trigger. Cross-check against the private
    API response and saved reference before treating any result as authoritative.
    """
    if not isinstance(body, bytes) or not 0 < len(body) <= MAX_EVENT_BYTES or not _secret(events_secret, 'test_events_'):
        raise ValueError('invalid event')
    obj = _json(body)
    try:
        if not isinstance(obj, dict) or obj['environment'] != 'test' or obj['event'] != 'transaction.updated':
            raise ValueError('invalid event')
        signature = obj['signature']
        props = signature['properties']
        timestamp = obj['timestamp']
        data = obj['data']
        if (not isinstance(props, list) or tuple(props) not in _PROPERTIES
                or type(timestamp) is not int or not 1_000_000_000 <= timestamp <= 9_999_999_999):
            raise ValueError('invalid signature')
        transaction = data['transaction']
        transaction_id = transaction['id']
        status = transaction['status'] if 'transaction.status' in props else None
        amount = transaction['amount_in_cents'] if 'transaction.amount_in_cents' in props else None
        if (not isinstance(transaction_id, str) or len(transaction_id) > 128 or not _ID.fullmatch(transaction_id)
                or status is not None and (not isinstance(status, str) or status not in _STATUSES)
                or 'transaction.status' in props and status is None
                or 'transaction.amount_in_cents' in props and (type(amount) is not int or amount <= 0)):
            raise ValueError('invalid transaction fields')
        values = {'transaction.id': transaction_id, 'transaction.status': status,
                  'transaction.amount_in_cents': amount}
        parts = [str(values[prop]) for prop in props]
        body_checksum = signature.get('checksum')
        if 'checksum' in signature and body_checksum is None:
            raise ValueError('invalid checksum')
        if checksum is None and body_checksum is None:
            raise ValueError('missing checksum')
        expected = hashlib.sha256((''.join(parts) + str(timestamp) + events_secret).encode()).hexdigest()
        for supplied in (checksum, body_checksum):
            if supplied is not None and (not isinstance(supplied, str) or not _HEX.fullmatch(supplied) or not hmac.compare_digest(supplied.lower(), expected)):
                raise ValueError('invalid checksum')
        return AuthenticatedEvent(transaction_id, status, amount)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('invalid event') from exc


def widget_integrity(reference: str, cents: int, secret: str, expiration: str | None = None) -> str:
    if (not isinstance(reference, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', reference)
            or type(cents) is not int or cents <= 0 or not _secret(secret, 'test_integrity_')
            or expiration is not None and (not isinstance(expiration, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z', expiration))):
        raise ValueError('invalid widget input')
    return hashlib.sha256(f'{reference}{cents}COP{expiration or ""}{secret}'.encode()).hexdigest()
