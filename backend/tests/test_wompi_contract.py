import hashlib
import json
import pytest
from pagos.wompi_security import verify_event, widget_integrity
from pagos.wompi_client import WompiClient, WompiError


def signed_event():
    data = {'transaction': {'id': '123-456', 'status': 'APPROVED', 'reference': 'ref'}}
    checksum = hashlib.sha256(b'123-4561700000000test_events_fixture').hexdigest()
    return json.dumps({'event': 'transaction.updated', 'environment': 'test', 'data': data,
                       'timestamp': 1700000000, 'signature': {'properties': ['transaction.id'],
                                                              'checksum': checksum}}).encode(), checksum


def canonical_event():
    obj = json.loads(signed_event()[0])
    obj['data']['transaction']['amount_in_cents'] = 1234
    obj['signature']['properties'] = ['transaction.id', 'transaction.status', 'transaction.amount_in_cents']
    obj['signature']['checksum'] = hashlib.sha256(b'123-456APPROVED12341700000000test_events_fixture').hexdigest()
    return json.dumps(obj).encode()


def test_canonical_event_exposes_signed_fields():
    event = verify_event(canonical_event(), 'test_events_fixture')
    assert (event.transaction_id, event.status, event.amount_in_cents) == ('123-456', 'APPROVED', 1234)


@pytest.mark.parametrize('field,value', [('id', 'abc-123'), ('status', 'OTHER'), ('amount_in_cents', 0), ('amount_in_cents', True)])
def test_canonical_event_rejects_invalid_fields(field, value):
    obj = json.loads(canonical_event())
    obj['data']['transaction'][field] = value
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture')


def test_old_ten_digit_timestamp_remains_valid():
    obj = json.loads(canonical_event())
    obj['timestamp'] = 1000000000
    obj['signature']['checksum'] = hashlib.sha256(b'123-456APPROVED12341000000000test_events_fixture').hexdigest()
    assert verify_event(json.dumps(obj).encode(), 'test_events_fixture').transaction_id == '123-456'


@pytest.mark.parametrize('timestamp', [999999999, 10000000000, True, '1700000000'])
def test_timestamp_requires_ten_digit_json_integer(timestamp):
    obj = json.loads(canonical_event())
    obj['timestamp'] = timestamp
    obj['signature']['checksum'] = hashlib.sha256(f'123-456APPROVED1234{timestamp}test_events_fixture'.encode()).hexdigest()
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture')


def test_checksum_cannot_shift_boundary_between_amount_and_timestamp():
    obj = json.loads(canonical_event())
    obj['data']['transaction']['amount_in_cents'] = 12341
    obj['timestamp'] = 700000000
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture')


def test_integrity():
    assert widget_integrity('ref', 1234, 'test_integrity_fixture') == hashlib.sha256(b'ref1234COPtest_integrity_fixture').hexdigest()
    assert widget_integrity('ref', 1234, 'test_integrity_fixture', '2026-01-01T00:00:00.000Z') == hashlib.sha256(b'ref1234COP2026-01-01T00:00:00.000Ztest_integrity_fixture').hexdigest()


def test_signed_id_only_does_not_expose_unsigned_financial_data():
    body, checksum = signed_event()
    assert verify_event(body, 'test_events_fixture', checksum).transaction_id == '123-456'


@pytest.mark.parametrize('mutation', ['checksum', 'environment', 'duplicate_property', 'unsigned_id', 'duplicate_key'])
def test_invalid_events(mutation):
    body, checksum = signed_event()
    obj = json.loads(body)
    if mutation == 'checksum': checksum = '0' * 64
    if mutation == 'environment': obj['environment'] = 'prod'
    if mutation == 'duplicate_property': obj['signature']['properties'].append('transaction.id')
    if mutation == 'unsigned_id': obj['signature']['properties'] = ['transaction.status']
    body = json.dumps(obj).encode()
    if mutation == 'duplicate_key': body = body.replace(b'"environment": "test"', b'"environment": "test", "environment": "test"')
    with pytest.raises(ValueError): verify_event(body, 'test_events_fixture', checksum)


def test_event_body_only_and_variable_order():
    obj = json.loads(signed_event()[0])
    obj['signature']['properties'] = ['transaction.status', 'transaction.id']
    obj['signature']['checksum'] = hashlib.sha256(b'APPROVED123-4561700000000test_events_fixture').hexdigest()
    assert verify_event(json.dumps(obj).encode(), 'test_events_fixture').transaction_id == '123-456'


@pytest.mark.parametrize('value', [None, '', True, [], {}, 1.5])
def test_event_rejects_ambiguous_signed_values(value):
    obj = json.loads(signed_event()[0])
    obj['data']['transaction']['status'] = value
    obj['signature']['properties'].append('transaction.status')
    with pytest.raises(ValueError):
        verify_event(json.dumps(obj).encode(), 'test_events_fixture')


@pytest.mark.asyncio
async def test_bounded_body_reader():
    from pagos.wompi_security import read_event_body, MAX_EVENT_BYTES
    async def chunks(*values):
        for value in values:
            yield value
    assert await read_event_body(chunks(b'ab', b'cd')) == b'abcd'
    with pytest.raises(ValueError): await read_event_body(chunks(b'a' * MAX_EVENT_BYTES, b'x'))


def test_checksum_cannot_authenticate_changed_id_with_ambiguous_property_boundaries():
    obj = json.loads(signed_event()[0])
    obj['data']['transaction']['id'] = '123-45'
    obj['data']['transaction']['extra'] = '6'
    obj['signature']['properties'] = ['transaction.id', 'transaction.extra']
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture')


def test_present_null_body_checksum_is_rejected():
    obj = json.loads(signed_event()[0])
    checksum = obj['signature']['checksum']
    obj['signature']['checksum'] = None
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture', checksum)


def test_event_size_and_no_checksum():
    body, _ = signed_event()
    with pytest.raises(ValueError): verify_event(body + b' ' * 65536, 'test_events_fixture')
    obj = json.loads(body)
    del obj['signature']['checksum']
    with pytest.raises(ValueError): verify_event(json.dumps(obj).encode(), 'test_events_fixture')


@pytest.mark.parametrize('key,timeout', [('prv_prod_key', 5), ('prv_test_', 5), ('prv_test_fixture', 0), ('prv_test_fixture', 31)])
def test_invalid_client_settings(key, timeout):
    with pytest.raises(WompiError): WompiClient(key, timeout)


def test_https_transport_fixed_host_headers_and_no_redirect(monkeypatch):
    import pagos.wompi_client as module
    calls = []
    class Response:
        status = 302
    class Connection:
        def __init__(self, *args, **kwargs): calls.append((args, kwargs))
        def request(self, *args, **kwargs): calls.append((args, kwargs))
        def getresponse(self): return Response()
        def close(self): calls.append('closed')
    monkeypatch.setattr(module.http.client, 'HTTPSConnection', Connection)
    with pytest.raises(WompiError): module._request('123-456', 'prv_test_fixture', 5)
    assert calls[0][0] == ('sandbox.wompi.co', 443)
    assert calls[0][1]['timeout'] == 5
    assert calls[1][0] == ('GET', '/v1/transactions/123-456')
    assert calls[1][1]['headers']['Authorization'] == 'Bearer prv_test_fixture'
    assert calls[-1] == 'closed'


@pytest.mark.asyncio
async def test_event_lookup_cross_checks_saved_reference_and_signed_values(monkeypatch):
    import pagos.wompi_client as module
    payload = {'id': '123-456', 'reference': 'ref', 'status': 'APPROVED', 'amount_in_cents': 1234, 'currency': 'COP'}
    monkeypatch.setattr(module, '_request', lambda *args: json.dumps({'data': payload}).encode())
    client = WompiClient('prv_test_fixture', 5)
    event = verify_event(canonical_event(), 'test_events_fixture')
    assert (await client.get_transaction_for_event(event, 'ref', expected_amount_in_cents=1234)).id == event.transaction_id
    for field, value in [('reference', 'other'), ('status', 'DECLINED'), ('amount_in_cents', 1235), ('currency', 'USD')]:
        old = payload[field]
        payload[field] = value
        with pytest.raises(WompiError): await client.get_transaction_for_event(event, 'ref', expected_amount_in_cents=1234)
        payload[field] = old


@pytest.mark.asyncio
async def test_id_only_event_requires_saved_amount(monkeypatch):
    import pagos.wompi_client as module
    payload = {'id': '123-456', 'reference': 'ref', 'status': 'APPROVED', 'amount_in_cents': 1234, 'currency': 'COP'}
    monkeypatch.setattr(module, '_request', lambda *args: json.dumps({'data': payload}).encode())
    client = WompiClient('prv_test_fixture', 5)
    event = verify_event(signed_event()[0], 'test_events_fixture')
    with pytest.raises(WompiError): await client.get_transaction_for_event(event, 'ref')
    with pytest.raises(WompiError): await client.get_transaction_for_event(event, 'ref', expected_amount_in_cents=1)
    assert (await client.get_transaction_for_event(event, 'ref', expected_amount_in_cents=1234)).id == '123-456'


@pytest.mark.asyncio
async def test_client_rejects_untrusted_response(monkeypatch):
    import pagos.wompi_client as module
    monkeypatch.setattr(module, '_request', lambda *args: b'{"data":{"id":"other","reference":"ref","status":"APPROVED","amount_in_cents":1234,"currency":"COP"}}')
    with pytest.raises(WompiError): await WompiClient('prv_test_fixture', 5).get_transaction('123-456')


@pytest.mark.asyncio
async def test_client_queries_signed_id_and_validates_response(monkeypatch):
    import pagos.wompi_client as module
    seen = []
    def request(transaction_id, private_key, timeout):
        seen.append((transaction_id, private_key, timeout))
        return b'{"data":{"id":"123-456","reference":"ref","status":"APPROVED","amount_in_cents":1234,"currency":"COP"}}'
    monkeypatch.setattr(module, '_request', request)
    result = await WompiClient('prv_test_fixture', 5).get_transaction('123-456')
    assert (result.id, result.reference, result.status, result.amount_in_cents, result.currency) == ('123-456', 'ref', 'APPROVED', 1234, 'COP')
    assert seen == [('123-456', 'prv_test_fixture', 5)]
    with pytest.raises(WompiError): await WompiClient('prv_test_fixture', 5).get_transaction('../bad')
