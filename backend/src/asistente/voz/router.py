"""Local-only browser boundary and private loopback transport for voice."""
import asyncio
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException as SocketError
from ipaddress import ip_address
import json
import os
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from asistente import local_enabled
from compartido.config import settings

from .text import MAX_TOKEN, issue, open_ticket, spoken

router = APIRouter(prefix='/asistente/voz', tags=['asistente voz local'])
MAX_AUDIO = 4 * 1024 * 1024
MAX_WAV = 8 * 1024 * 1024
VOICE_NAMES = ('es_MX-ald-medium','es_ES-davefx-medium')
_slot = asyncio.Lock()


@dataclass(frozen=True)
class Config:
    origin: str
    port: int
    secret: str


class Transcript(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    texto: str = Field(max_length=500)
    modelo: Literal['base','small']
    ms: int = Field(ge=0, le=60000)
    carga_ms: int = Field(ge=0, le=60000)
    duracion_s: float = Field(gt=0, le=30)


def config(request: Request):
    if (settings.environment != 'local' or not local_enabled(settings.environment)
            or os.getenv('ASISTENTE_IA_VOZ_LOCAL') != '1' or request.client is None):
        return None
    try:
        if not ip_address(request.client.host).is_loopback:
            return None
    except ValueError:
        return None
    origin, port, secret = (os.getenv(key, '') for key in ('AI_VOICE_ORIGIN','AI_VOICE_PORT','AI_VOICE_SECRET'))
    origin_match = re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})', origin)
    if (not origin_match or not 1024 <= int(origin_match[1]) <= 65535
            or not re.fullmatch(r'[0-9]{1,5}', port) or not 1024 <= int(port) <= 65535
            or not re.fullmatch(r'[0-9a-f]{64}', secret)):
        return None
    return Config(origin, int(port), secret)


def options(request, *, posting=False):
    cfg = config(request)
    if cfg is None:
        raise HTTPException(404, 'Voz no habilitada.')
    if posting and request.headers.getlist('origin') != [cfg.origin]:
        raise HTTPException(403, 'Usá la página local del laboratorio para activar la voz.')
    return cfg


def response_ticket(request, message, cards):
    cfg = config(request)
    if cfg is None or request.headers.getlist('origin') != [cfg.origin]:
        return None
    return issue(cfg.secret, spoken(message, cards or []))


def _call(cfg, path, body, mime, timeout):
    headers = {'Authorization':f'Bearer {cfg.secret}'}
    if mime:
        headers['Content-Type'] = mime
    conn = HTTPConnection('127.0.0.1', cfg.port, timeout=timeout)
    try:
        conn.request('POST' if body is not None else 'GET', path, body, headers)
        response = conn.getresponse()
        limit = MAX_WAV if path == '/tts' and response.status == 200 else 8192
        data = response.read(limit+1)
        if len(data) > limit:
            raise OSError('Oversized local response')
        return response.status, {key.lower():val for key,val in response.getheaders()}, data
    finally:
        conn.close()


async def relay(cfg, path, body=None, mime=None):
    timeout = 2 if body is None else 28
    try:
        async with asyncio.timeout(timeout):
            return await asyncio.to_thread(_call, cfg, path, body, mime, timeout)
    except TimeoutError:
        raise HTTPException(503, 'Se agotó la espera del servicio local de voz.') from None
    except (OSError, SocketError):
        raise HTTPException(503, 'El servicio local de voz no está disponible.') from None


async def bounded(request, maximum, mime):
    types = request.headers.getlist('content-type')
    if len(types) != 1 or types[0].split(';',1)[0].strip().lower() != mime:
        raise HTTPException(415, 'Formato de voz no compatible.')
    lengths = request.headers.getlist('content-length')
    if lengths and (len(lengths) != 1 or not re.fullmatch('[0-9]{1,10}', lengths[0])):
        raise HTTPException(400, 'La solicitud de voz no está completa.')
    if lengths and int(lengths[0]) > maximum:
        raise HTTPException(413, 'La solicitud de voz supera el límite.')
    data = bytearray()
    try:
        async with asyncio.timeout(8):
            async for chunk in request.stream():
                if len(data)+len(chunk) > maximum:
                    raise HTTPException(413, 'La solicitud de voz supera el límite.')
                data.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, 'No llegó la solicitud de voz completa.') from None
    return bytes(data)


def check_status(status):
    if status == 200:
        return
    messages = {413:'El audio supera el límite de tamaño o duración.',
                415:'Formato de audio no compatible.',
                422:'El audio no se pudo leer o no contiene voz reconocible.',
                429:'Ya hay otro turno de voz en curso.'}
    raise HTTPException(status, messages[status]) if status in messages else HTTPException(503, 'No se pudo procesar la voz local.')


def capacity():
    if _slot.locked():
        raise HTTPException(429,'Ya hay otro turno de voz en curso.')


@router.get('/estado', summary='Disponibilidad de la voz local')
async def status(request: Request, response: Response):
    cfg = options(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        code, _, body = await relay(cfg, '/health')
        found = json.loads(body)
        if (code == 200 and isinstance(found, dict) and found.get('stt') in ('base','small')
                and found.get('tts') in VOICE_NAMES):
            return dict(disponible=True, stt=found['stt'], tts=found['tts'])
    except (HTTPException, ValueError, UnicodeError):
        pass
    return dict(disponible=False)


@router.post('/transcribir', response_model=Transcript, summary='Transcribir WebM/Opus sin buscar viajes')
async def transcribe(request: Request, response: Response):
    cfg = options(request, posting=True)
    capacity()
    async with _slot:
        raw = await bounded(request, MAX_AUDIO, 'audio/webm')
        code, _, payload = await relay(cfg, '/stt', raw, 'audio/webm')
        check_status(code)
        try:
            result = Transcript.model_validate_json(payload)
        except ValidationError:
            raise HTTPException(503, 'No llegó una transcripción válida.') from None
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.post('/sintetizar', summary='Leer una respuesta firmada del asistente')
async def synthesize(request: Request):
    cfg = options(request, posting=True)
    capacity()
    async with _slot:
        raw = await bounded(request, MAX_TOKEN + 32, 'application/json')
        try:
            obj = json.loads(raw)
        except (ValueError, UnicodeError):
            obj = None
        phrase = open_ticket(cfg.secret, obj['token']) if isinstance(obj, dict) and set(obj) == {'token'} else None
        if phrase is None:
            raise HTTPException(422, 'La respuesta para leer no es válida o venció. Consultá de nuevo.')
        code, headers, wave = await relay(cfg, '/tts', json.dumps({'texto':phrase},ensure_ascii=False).encode(), 'application/json')
        check_status(code)
        model, elapsed = headers.get('x-voice-model'), headers.get('x-voice-ms','')
        if (headers.get('content-type') != 'audio/wav' or model not in VOICE_NAMES
                or not re.fullmatch('[0-9]{1,5}', elapsed) or int(elapsed) > 60000
                or wave[:4] != b'RIFF' or wave[8:12] != b'WAVE'):
            raise HTTPException(503, 'El servicio no devolvió audio válido.')
        return Response(wave, media_type='audio/wav', headers={
            'Cache-Control':'no-store', 'X-Voice-Model':model, 'X-Voice-Ms':elapsed, 'X-Content-Type-Options':'nosniff',
        })
