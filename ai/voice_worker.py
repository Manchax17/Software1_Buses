"""Private loopback voice worker in the existing Python 3.12 CPU lab."""
from argparse import ArgumentParser
from functools import lru_cache
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
from threading import BoundedSemaphore
from time import perf_counter
import wave

RATE = 16000
MAX_AUDIO = 4 * 1024 * 1024
MAX_WAV = 8 * 1024 * 1024
MAX_TEXT = 2600
STT = ('base', 'small')
TTS = ('es_MX-ald-medium', 'es_ES-davefx-medium')


class InputRejected(ValueError):
    def __init__(self, status=422):
        self.status = status


class BoundedWave(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_WAV:
            raise InputRejected(413)
        return super().write(data)


def decode(body):
    # Same decoded-duration guard as the independent mic experiment. No temp file.
    if not body.startswith(b'\x1aE\xdf\xa3'):
        raise InputRejected()
    import av
    import numpy as np

    frames, count = [], 0
    resample = av.AudioResampler(format='flt', layout='mono', rate=RATE)

    def append(converted):
        nonlocal count
        for frame in converted:
            samples = frame.to_ndarray().reshape(-1)
            count += samples.size
            if count > 30 * RATE:
                raise InputRejected(413)
            frames.append(samples)

    try:
        with av.open(BytesIO(body), mode='r', format='matroska') as container:
            streams = container.streams
            if len(streams) != 1 or streams[0].type != 'audio' or streams[0].codec_context.name != 'opus':
                raise InputRejected()
            for frame in container.decode(audio=0):
                append(resample.resample(frame))
            append(resample.resample(None))
    except av.error.FFmpegError:
        raise InputRejected() from None
    if count < RATE // 10:
        raise InputRejected()
    pcm = np.concatenate(frames)
    if not np.isfinite(pcm).all() or np.max(np.abs(pcm)) < 0.0001:
        raise InputRejected()
    return pcm


@lru_cache(maxsize=1)
def recognizer(models, name):
    from faster_whisper import WhisperModel

    return WhisperModel(str(models / f'whisper-{name}'), device='cpu', compute_type='int8',
                        local_files_only=True, cpu_threads=4, num_workers=1)


def recognize(models, name, body):
    pcm = decode(body)
    start = perf_counter()
    engine = recognizer(models, name)
    ready = perf_counter()
    segments, _ = engine.transcribe(pcm, language='es', beam_size=5, vad_filter=True,
                                     condition_on_previous_text=False, temperature=0, max_new_tokens=160)
    text = ' '.join(part.text.strip() for part in segments).strip()
    if len(text) > 500:
        raise InputRejected(413)
    return dict(texto=text, modelo=name, ms=round((perf_counter()-ready)*1000),
                carga_ms=round((ready-start)*1000), duracion_s=round(pcm.size/RATE, 2))


@lru_cache(maxsize=1)
def voice(models, name):
    import onnxruntime as ort
    from piper_tts import PiperVoice
    from piper_tts.config import PiperConfig

    path = models / name / f'{name}.onnx'
    opts = ort.SessionOptions()
    opts.intra_op_num_threads, opts.inter_op_num_threads = 4, 1
    sess = ort.InferenceSession(str(path), sess_options=opts, providers=['CPUExecutionProvider'])
    return PiperVoice(session=sess, config=PiperConfig.from_dict(json.loads(path.with_suffix('.onnx.json').read_text())))


def synthesize(models, name, text):
    start = perf_counter()
    engine = voice(models, name)
    with BoundedWave() as raw:
        with wave.open(raw, 'wb') as wav:
            engine.synthesize_wav(text, wav)
        return raw.getvalue(), round((perf_counter()-start)*1000)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *_):
        pass

    def finish_response(self, status, body, mime, headers=()):
        self.close_connection = True
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            pass

    def structured(self, status, obj):
        self.finish_response(status, json.dumps(obj, ensure_ascii=False).encode(), 'application/json')

    def authorized(self):
        auth = self.headers.get_all('Authorization', [])
        return len(auth) == 1 and compare_digest(auth[0].encode('latin1'), self.server.authorization)

    def do_GET(self):
        if not self.authorized():
            return self.structured(401, {'error':'auth'})
        if self.path != '/health':
            return self.structured(404, {'error':'route'})
        self.structured(200, {'stt':self.server.stt,'tts':self.server.tts})

    def do_POST(self):
        if not self.authorized():
            return self.structured(401, {'error':'auth'})
        if self.path not in {'/stt','/tts'}:
            return self.structured(404, {'error':'route'})
        is_stt = self.path == '/stt'
        types = self.headers.get_all('Content-Type', [])
        if len(types) != 1 or types[0].split(';',1)[0].strip().lower() != ('audio/webm' if is_stt else 'application/json'):
            return self.structured(415, {'error':'format'})
        lengths = self.headers.get_all('Content-Length', [])
        if (self.headers.get('Transfer-Encoding') or len(lengths) != 1 or len(lengths[0]) > 10
                or not lengths[0].isascii() or not lengths[0].isdecimal() or int(lengths[0]) < 1):
            return self.structured(400, {'error':'length'})
        count = int(lengths[0])
        if count > (MAX_AUDIO if is_stt else 8192):
            return self.structured(413, {'error':'length'})
        if not self.server.slot.acquire(blocking=False):
            return self.structured(429, {'error':'busy'})
        try:
            try:
                body = self.rfile.read(count)
            except OSError:
                return self.structured(408, {'error':'read'})
            if len(body) != count:
                return self.structured(400, {'error':'length'})
            if is_stt:
                result = recognize(self.server.models, self.server.stt, body)
                return self.structured(200, result)
            data = json.loads(body)
            if (not isinstance(data, dict) or set(data) != {'texto'} or not isinstance(data['texto'], str)
                    or not 0 < len(data['texto'].strip()) <= MAX_TEXT):
                raise InputRejected()
            audio, elapsed = synthesize(self.server.models, self.server.tts, data['texto'])
            self.finish_response(200, audio, 'audio/wav', (('X-Voice-Model', self.server.tts), ('X-Voice-Ms', str(elapsed))))
        except InputRejected as exc:
            self.structured(exc.status, {'error':'input'})
        except (json.JSONDecodeError, UnicodeError):
            self.structured(422, {'error':'input'})
        except (RuntimeError, OSError, ValueError):
            self.structured(503, {'error':'engine'})
        finally:
            self.server.slot.release()


def serve(port, secret, models, stt, tts):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.authorization = f'Bearer {secret}'.encode()
    server.models, server.stt, server.tts = models, stt, tts
    server.slot = BoundedSemaphore(1)
    return server


def main():
    cli = ArgumentParser(description='Worker privado STT/TTS, CPU y modelos existentes.')
    cli.add_argument('--port', type=int, required=True, help='Puerto loopback del worker')
    cli.add_argument('--models', type=Path, required=True, help='Directorio local de pesos existentes')
    args = cli.parse_args()
    secret = os.getenv('AI_VOICE_SECRET', '')
    stt = os.getenv('AI_VOICE_STT', 'small')
    tts = os.getenv('AI_VOICE_TTS', 'es_MX-ald-medium')
    if not 1024 <= args.port <= 65535 or not re.fullmatch(r'[0-9a-f]{64}', secret):
        cli.error('Puerto o configuración privada no válidos.')
    if stt not in STT or tts not in TTS:
        cli.error('Perfil de voz local no reconocido.')
    if not all(p.is_file() for p in (args.models/f'whisper-{stt}'/'model.bin',
                                        args.models/tts/f'{tts}.onnx', args.models/tts/f'{tts}.onnx.json')):
        cli.error('Faltan archivos locales de voz. No se descargan automáticamente.')
    os.environ.update(CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                      OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='4')
    with serve(args.port, secret, args.models, stt, tts) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
