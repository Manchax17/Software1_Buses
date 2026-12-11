"""Bounded CPU ablations on existing synthetic and matched independent TTS sources."""
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
import wave

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from piper_tts import PiperVoice

from bench import distance, tokens

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'diagnosis-mic'
SYN = ROOT / 'recordings-synthetic'
GOLD = {row['file']: row for row in json.loads((SYN / 'manifest.json').read_text())['cases']}
FILES = ['R01-noise12.wav', 'R03-clean.wav', 'R05-clean.wav', 'R06-clean.wav', 'R07-clean.wav']
VOICES = ['es_MX-ald-medium', 'es_ES-davefx-medium']


def info(path):
    with wave.open(str(path)) as wav:
        frames = np.frombuffer(wav.readframes(wav.getnframes()), '<i2').astype('float32') / 32768
        return dict(rate_hz=wav.getframerate(), channels=wav.getnchannels(), seconds=len(frames)/wav.getframerate(),
                    peak=float(max(abs(frames))), rms=float(np.sqrt(np.mean(frames**2))),
                    quiet_ratio=float(np.mean(abs(frames) < 0.002)))


def run(model, audio, reference, **overrides):
    options = dict(language='es', beam_size=5, vad_filter=False, condition_on_previous_text=False, temperature=0)
    options.update(overrides)
    start = perf_counter()
    seq, detected = model.transcribe(audio, **options)
    text = ' '.join(part.text.strip() for part in seq).strip()
    ref, hyp = tokens(reference), tokens(text)
    metrics = dict(words=len(ref), word_errors=distance(ref, hyp), chars=len(''.join(ref)),
                   char_errors=distance(''.join(ref), ''.join(hyp)))
    return metrics | dict(text=text, language=detected.language, audio_after_vad_s=detected.duration_after_vad,
                          wall_ms=(perf_counter()-start)*1000, options=options)


def main():
    OUT.mkdir(exist_ok=False)
    cpu = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, set(cpu[:4]))
    sources = {name: info(SYN / name) for name in FILES}
    for voice in VOICES:
        voice_dir = OUT / voice
        voice_dir.mkdir()
        engine = PiperVoice.load(ROOT / 'models' / voice / f'{voice}.onnx', use_cuda=False)
        assert engine.session.get_providers() == ['CPUExecutionProvider']
        for name in FILES:
            path = voice_dir / name
            with wave.open(str(path), 'wb') as wav:
                engine.synthesize_wav(GOLD[name]['reference'], wav)
            sources[str(path.relative_to(OUT))] = info(path) | {'sha256': sha256(path.read_bytes()).hexdigest()}
        del engine
    observed = []
    with (OUT / 'observations.jsonl').open('x') as output:
        for key in ['base', 'small']:
            engine = WhisperModel(str(ROOT / 'models' / f'whisper-{key}'), device='cpu', compute_type='int8',
                                  local_files_only=True, cpu_threads=4, num_workers=1)
            def note(name, variant, audio, **params):
                data = run(engine, audio, GOLD[name]['reference'] if name in GOLD else '', **params)
                record = dict(model=key, case=name, variant=variant, result=data)
                observed.append(record)
                output.write(json.dumps(record, ensure_ascii=False)+'\n')
                output.flush()
                print(key, name, variant, data['word_errors'], data['text'][:120], flush=True)
                return data
            for name in FILES:
                original = SYN / name
                assert sha256(original.read_bytes()).hexdigest() == GOLD[name]['sha256']
                baseline = note(name, 'origin', str(original))
                samples = decode_audio(str(original), sampling_rate=16000)
                assert samples.dtype == np.float32 and samples.ndim == 1 and np.isfinite(samples).all()
                if name in {'R03-clean.wav', 'R05-clean.wav'}:
                    direct = note(name, 'same_pcm16k', samples)
                    assert direct['text'] == baseline['text'], 'Path/PCM decode parity differs'
                note(name, 'vad', str(original), vad_filter=True)
                note(name, 'beam1', str(original), beam_size=1)
                if name in {'R03-clean.wav', 'R05-clean.wav'}:
                    silence = np.pad(samples, (32000, 32000))
                    note(name, 'padding', silence)
                    note(name, 'padding_vad', silence, vad_filter=True)
                for voice in VOICES:
                    note(name, voice, str(OUT / voice / name))
            quiet = np.zeros(96000, dtype=np.float32)
            note('silence-6s', 'origin', quiet)
            note('silence-6s', 'vad', quiet, vad_filter=True)
            del engine
    (OUT / 'sources.json').write_text(json.dumps(sources, indent=2)+'\n')
    print('Observed',len(observed),'bounded CPU runs',flush=True)


if __name__ == '__main__':
    main()
