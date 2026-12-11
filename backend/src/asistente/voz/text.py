"""Project only verified response data to speech; sign the ephemeral projection."""
from base64 import b64decode, urlsafe_b64encode
from decimal import Decimal
import hmac
import json
from time import time
import unicodedata

from asistente.router import BOGOTA, ViajeAsistente

MAX_TEXT = 2600
MAX_TOKEN = 15000
TTL = 600
_UNITS = ('cero','uno','dos','tres','cuatro','cinco','seis','siete','ocho','nueve','diez','once','doce',
          'trece','catorce','quince','dieciséis','diecisiete','dieciocho','diecinueve','veinte','veintiuno',
          'veintidós','veintitrés','veinticuatro','veinticinco','veintiséis','veintisiete','veintiocho','veintinueve')
_TENS = ('','','','treinta','cuarenta','cincuenta','sesenta','setenta','ochenta','noventa')
_HUNDREDS = ('','ciento','doscientos','trescientos','cuatrocientos','quinientos','seiscientos','setecientos','ochocientos','novecientos')
_MONTHS = 'enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split()


def number(n, apocope=False):
    if n < 0 or n >= 10**9:
        return str(n)
    if n < 30:
        value = _UNITS[n]
    elif n < 100:
        units = n % 10
        value = _TENS[n//10] + (' y ' + number(units) if units else '')
    elif n < 1000:
        value = 'cien' if n == 100 else _HUNDREDS[n//100] + (' ' + number(n%100) if n%100 else '')
    elif n < 10**6:
        thousands, rest = divmod(n, 1000)
        value = ('mil' if thousands == 1 else number(thousands, True) + ' mil') + (' ' + number(rest) if rest else '')
    else:
        millions, rest = divmod(n, 10**6)
        value = ('un millón' if millions == 1 else number(millions, True) + ' millones') + (' ' + number(rest) if rest else '')
    if apocope:
        if value.endswith('veintiuno'):
            return value[:-len('veintiuno')] + 'veintiún'
        if value.endswith('uno'):
            return value[:-3] + 'un'
    return value


def clock(hour, minute):
    if not minute and hour in (0,12):
        return 'medianoche' if hour == 0 else 'mediodía'
    part = 'de la madrugada' if hour < 6 else 'de la mañana' if hour < 12 else 'de la tarde' if hour < 19 else 'de la noche'
    h = 'una' if hour % 12 == 1 else number(hour % 12 or 12)
    return h + (' y ' + number(minute) if minute else '') + ' ' + part


def money(value: Decimal):
    pesos = int(value)
    cents = int((value - pesos) * 100)
    phrase = number(pesos, True) + (' peso colombiano' if pesos == 1 else ' pesos colombianos')
    return phrase + (' con ' + number(cents, True) + (' centavo' if cents == 1 else ' centavos') if cents else '')


def spoken(message: str, cards: list[ViajeAsistente]) -> str:
    parts = [message]
    for trip in cards:
        dt = trip.fecha_hora_salida.astimezone(BOGOTA)
        seats = 'una silla disponible' if trip.sillas_disponibles == 1 else f'{number(trip.sillas_disponibles)} sillas disponibles'
        date = f'{number(dt.day)} de {_MONTHS[dt.month-1]} de {number(dt.year)}'
        parts.append(f'De {trip.origen} a {trip.destino}. Sale el {date}, a las {clock(dt.hour, dt.minute)}. '
                     f'Precio por pasaje: {money(trip.tarifa_base)}. {seats}.')
    return unicodedata.normalize('NFC', ' '.join(parts))


def signature(secret, payload):
    return hmac.digest(bytes.fromhex(secret), b'transpamplona-voz-v1:' + payload, 'sha256').hex()


def issue(secret, text, *, now=None):
    if not 0 < len(text) <= MAX_TEXT:
        return None
    payload = urlsafe_b64encode(json.dumps([int(time() if now is None else now)+TTL, text], ensure_ascii=False).encode())
    return payload.decode() + '.' + signature(secret, payload)


def open_ticket(secret, token, *, now=None):
    if not isinstance(token, str) or not token.isascii() or len(token) > MAX_TOKEN or token.count('.') != 1:
        return None
    raw, sig = token.split('.')
    if not hmac.compare_digest(signature(secret, raw.encode()), sig):
        return None
    try:
        expiry, phrase = json.loads(b64decode(raw, altchars=b'-_', validate=True))
        if type(expiry) is not int or expiry <= (time() if now is None else now):
            return None
        return phrase if isinstance(phrase, str) and 0 < len(phrase) <= MAX_TEXT else None
    except (ValueError, TypeError):
        return None
