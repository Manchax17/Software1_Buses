import json
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from asistente.router import ViajeAsistente
from asistente.voz import text
from asistente.voz import router as module

API = '/asistente/voz'
ORIGIN = 'http://127.0.0.1:5188'
HEADERS = {'Origin':ORIGIN}


@pytest.fixture
async def endpoint(monkeypatch):
    monkeypatch.setenv('ASISTENTE_IA_LOCAL','1')
    monkeypatch.setenv('ASISTENTE_IA_VOZ_LOCAL','1')
    monkeypatch.setenv('AI_VOICE_ORIGIN',ORIGIN)
    monkeypatch.setenv('AI_VOICE_SECRET','c'*64)
    monkeypatch.setenv('AI_VOICE_PORT','8771')
    monkeypatch.setattr(module.settings,'environment','local')
    worker=AsyncMock()
    monkeypatch.setattr(module,'relay',worker)
    app=FastAPI()
    app.include_router(module.router)
    async with AsyncClient(transport=ASGITransport(app=app,client=('127.0.0.1',9010)),base_url='http://127.0.0.1') as client:
        yield client,worker


def test_projection_uses_canonical_names_time_and_price_without_changing_cards():
    trip=ViajeAsistente.model_validate({'id_viaje':3,'origen':'Pamplona','destino':'Cúcuta',
        'fecha_hora_salida':datetime(2026,12,15,19,tzinfo=timezone.utc),'tarifa_base':Decimal('30000.00'),'sillas_disponibles':1})
    before=trip.model_dump_json()
    spoken=text.spoken('Estas salidas cumplen los filtros.',[trip])
    assert 'De Pamplona a Cúcuta' in spoken
    assert 'quince de diciembre de dos mil veintiséis' in spoken
    assert 'dos de la tarde' in spoken and 'treinta mil pesos colombianos' in spoken
    assert 'una silla disponible' in spoken and trip.model_dump_json()==before
    assert text.spoken('Indicame la ciudad de salida.',[])=='Indicame la ciudad de salida.'


async def test_gate_declines_non_origin_off_and_production(endpoint,monkeypatch):
    client,worker=endpoint
    assert (await client.post(API+'/transcribir',content=b'abc')).status_code==403
    monkeypatch.setenv('ASISTENTE_IA_VOZ_LOCAL','0')
    assert (await client.get(API+'/estado')).status_code==404
    monkeypatch.setenv('ASISTENTE_IA_VOZ_LOCAL','1')
    monkeypatch.setattr(module.settings,'environment','production')
    assert (await client.get(API+'/estado')).status_code==404
    worker.assert_not_awaited()


async def test_audio_boundaries_readiness_and_transcript_do_not_execute_tools(endpoint):
    client,worker=endpoint
    assert (await client.post(API+'/transcribir',content=b'a',headers=HEADERS)).status_code==415
    webm=HEADERS|{'Content-Type':'audio/webm;codecs=opus'}
    assert (await client.post(API+'/transcribir',content=b'a',headers=webm|{'Content-Length':str(module.MAX_AUDIO+1)})).status_code==413
    worker.assert_not_awaited()
    worker.return_value=(200,{},json.dumps({'stt':'small','tts':'es_MX-ald-medium'}).encode())
    assert (await client.get(API+'/estado')).json()=={'disponible':True,'stt':'small','tts':'es_MX-ald-medium'}
    worker.return_value=(200,{},b'{"texto":"Consulta editable","modelo":"small","ms":8,"carga_ms":0,"duracion_s":2}')
    result=await client.post(API+'/transcribir',content=b'webm',headers=webm)
    assert result.status_code==200 and result.json()['texto']=='Consulta editable'
    assert result.headers['cache-control']=='no-store'
    assert worker.call_args.args[1:3]==('/stt',b'webm')


async def test_speech_only_accepts_exact_valid_ticket_and_carries_bounded_metrics(endpoint):
    client,worker=endpoint
    assert (await client.post(API+'/sintetizar',json={'texto':'texto que el usuario proporcionó'},headers=HEADERS)).status_code==422
    token=text.issue('c'*64,'Viaje verificado')
    assert (await client.post(API+'/sintetizar',json={'token':token+'x'},headers=HEADERS)).status_code==422
    assert text.open_ticket('c'*64,text.issue('c'*64,'Vencido',now=1),now=1000) is None
    worker.assert_not_awaited()
    wave=b'RIFF'+b'\x24\0\0\0'+b'WAVEfmt '+b'\0'*24
    worker.return_value=(200,{'content-type':'audio/wav','x-voice-model':'es_MX-ald-medium','x-voice-ms':'12'},wave)
    response=await client.post(API+'/sintetizar',json={'token':token},headers=HEADERS)
    assert (response.status_code,response.content,response.headers['x-voice-ms'])==(200,wave,'12')
    assert json.loads(worker.call_args.args[2])=={'texto':'Viaje verificado'}
