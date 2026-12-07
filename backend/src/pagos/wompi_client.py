"""Read-only asynchronous Sandbox transaction lookup; no database/session access."""
import asyncio
import http.client
import re
import ssl
from dataclasses import dataclass

from .wompi_security import AuthenticatedEvent, _ID, _json


class WompiError(ValueError):
    """A lookup failed or the provider response was invalid; outcome is unknown."""


@dataclass(frozen=True)
class Transaction:
    id: str
    reference: str
    status: str
    amount_in_cents: int
    currency: str


def _request(transaction_id: str, private_key: str, timeout: int) -> bytes:
    connection = http.client.HTTPSConnection('sandbox.wompi.co', 443, timeout=timeout, context=ssl.create_default_context())
    try:
        connection.request('GET', '/v1/transactions/' + transaction_id,
                           headers={'Authorization': 'Bearer ' + private_key, 'Accept': 'application/json'})
        response = connection.getresponse()
        if response.status != 200:
            raise WompiError('provider request failed')
        body = response.read(65537)
        if len(body) > 65536:
            raise WompiError('provider response too large')
        return body
    except (OSError, http.client.HTTPException) as exc:
        raise WompiError('provider request failed') from None
    finally:
        connection.close()


class WompiClient:
    """Lookup by ID only. Cancellation/timeout cannot stop an already-running thread.

    A timed-out request may continue until its socket operations finish; callers must
    treat timeout, cancellation and provider errors as an unknown financial outcome.
    Never hold database transactions or row locks across this call.
    """
    def __init__(self, private_key: str, timeout: int = 10):
        if not isinstance(private_key, str) or not re.fullmatch(r'prv_test_[A-Za-z0-9]+', private_key):
            raise WompiError('invalid Sandbox key')
        if type(timeout) is not int or not 1 <= timeout <= 30:
            raise WompiError('invalid timeout')
        self.__private_key = private_key
        self.__timeout = timeout

    async def get_transaction_for_event(self, event: AuthenticatedEvent, expected_reference: str, *, expected_amount_in_cents: int | None = None) -> Transaction:
        """Cross-check a lookup trigger with provider values and saved purchase data."""
        if (not isinstance(event, AuthenticatedEvent) or not isinstance(expected_reference, str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', expected_reference)
                or type(expected_amount_in_cents) is not int or expected_amount_in_cents <= 0):
            raise WompiError('invalid reconciliation input')
        transaction = await self.get_transaction(event.transaction_id)
        if (transaction.reference != expected_reference or transaction.amount_in_cents != expected_amount_in_cents
                or event.status is not None and transaction.status != event.status
                or event.amount_in_cents is not None and transaction.amount_in_cents != event.amount_in_cents):
            raise WompiError('provider transaction mismatch')
        return transaction

    async def get_transaction(self, transaction_id: str) -> Transaction:
        if not isinstance(transaction_id, str) or len(transaction_id) > 128 or not _ID.fullmatch(transaction_id):
            raise WompiError('invalid transaction id')
        try:
            raw = await asyncio.wait_for(asyncio.to_thread(_request, transaction_id, self.__private_key, self.__timeout), self.__timeout)
            obj = _json(raw)
            data = obj['data']
            result = Transaction(id=data['id'], reference=data['reference'], status=data['status'],
                                 amount_in_cents=data['amount_in_cents'], currency=data['currency'])
            if (result.id != transaction_id or not isinstance(result.reference, str)
                    or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', result.reference)
                    or result.status not in ('APPROVED', 'DECLINED', 'PENDING', 'VOIDED', 'ERROR')
                    or type(result.amount_in_cents) is not int or result.amount_in_cents <= 0
                    or result.currency != 'COP'):
                raise WompiError('invalid provider response')
            return result
        except (TimeoutError, ValueError, KeyError, TypeError, AttributeError):
            raise WompiError('provider lookup failed or returned invalid data') from None
