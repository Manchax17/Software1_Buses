"""Offline voice benchmark: identical synthetic WAVs, paired semantic checks and CPU-only engines."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import resource
import statistics
import subprocess
from time import perf_counter
import unicodedata
import wave

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT / 'recordings-synthetic'
REPORTS = ROOT / 'reports'
LISTEN = ROOT / 'listen-controlled'
CASES = (
 ('R01','Parce, necesito ir desde Pamplona a Cúcuta mañana a las nueve de la mañana.',
  {'origen':r'(?:desde|de) pamplona','destino':r'(?:a|para) cucuta','fecha_relativa':r'manana','hora':r'(?:nueve|9) de la manana|0?9:00'},'parce'),
 ('R02','Sumercé, de Ábrego a Ocaña hoy, que queden al menos seis sillas.',
  {'origen':r'de abrego','destino':r'a ocana','fecha_relativa':r'hoy','cupo':r'al menos (?:seis|6) sillas'},'sumerce'),
 ('R03','Desde Chitagá hacia Cácota el dieciséis de diciembre, después de las dos de la tarde.',
  {'origen':r'desde chitaga','destino':r'hacia cacota','fecha':r'(?:dieciseis|16) de diciembre|16/12','desde_estricto':r'despues de (?:las )?(?:dos de la tarde|14:00|2 pm)'},None),
 ('R04','Necesito buscar desde Bucaramanga a Girón, somos seis y máximo treinta y cinco mil pesos por pasaje.',
  {'origen':r'desde bucaramanga','destino':r'a giron','grupo':r'somos (?:seis|6)','presupuesto_unitario':r'(?:treinta y cinco mil|35[.,]?000)(?: pesos)? por pasaje'},None),
 ('R05','El quince de diciembre de dos mil veintiséis, de Pamplona hacia Cúcuta.',
  {'fecha':r'(?:quince|15) de diciembre (?:de |del )?(?:dos mil veintiseis|2026)|15/12/2026','origen':r'de pamplona','destino':r'hacia cucuta'},None),
 ('R06','Mi esposa, mis dos hijos y yo viajamos de Cúcuta a Pamplona pasado mañana.',
  {'grupo':r'mi esposa[, ]+mis (?:dos|2) hijos y yo','origen':r'de cucuta','destino':r'a pamplona','fecha_relativa':r'pasado manana'},None),
 ('R07','Pille, quiero ir pa Ocaña desde Ábrego, con tope de veintinueve mil pesos por persona.',
  {'origen':r'desde abrego','destino':r'(?:pa|para|a)[\x27 ]+ocana','presupuesto_unitario':r'(?:veintinueve mil|29[.,]?000)(?: pesos)? por persona'},'pille'),
 ('R08','Perdón, quise decir desde Ocaña, no desde Ábrego. Mantené la fecha.',
  {'correccion_origen':r'desde ocana[, .]+no desde abrego','mantiene_fecha':r'mantene la fecha'},None),
 ('R09','Entre las ocho de la mañana y las tres de la tarde, desde Pamplona a Cúcuta.',
  {'origen':r'desde pamplona','destino':r'a cucuta','desde':r'(?:ocho|8) de la manana|0?8:00','hasta':r'(?:tres|3) de la tarde|15:00'},None),
 ('R10','Para Floridablanca desde Piedecuesta, tres adultos y dos niños, pero mínimo ocho cupos libres.',
  {'origen':r'desde piedecuesta','destino':r'para floridablanca','grupo':r'(?:tres|3) adultos y (?:dos|2) ninos','cupo':r'minimo (?:ocho|8) cupos libres'},None),
 ('R11','¿Sale algún bus de Chinácota hacia Los Patios mañana? Necesito llegar antes del mediodía.',
  {'origen':r'de chinacota','destino':r'hacia los patios','fecha_relativa':r'manana','llegada':r'llegar antes del medio ?dia'},None),
 ('R12','De Málaga a Bucaramanga, no antes del miércoles, y con noventa mil pesos en total para los cuatro.',
  {'origen':r'de malaga','destino':r'a bucaramanga','fecha_negada':r'no antes del miercoles','grupo':r'para los (?:cuatro|4)','presupuesto_total':r'(?:noventa mil|90[.,]?000) pesos en total'},None),
)
# These are fictional listening samples, not travel advice or live results.
ANSWERS = {
 '01_fecha_hora_precio': 'Para la prueba de Pamplona a Cúcuta, la salida es el quince de diciembre de dos mil veintiséis, a las dos de la tarde. El precio por pasaje es de treinta mil pesos colombianos.',
 '02_ciudades': 'Podés consultar viajes de Ábrego a Ocaña, de Chitagá a Cácota y de Piedecuesta a Floridablanca. También podés buscar de Chinácota a Los Patios.',
 '03_horario_y_cupo': 'La franja de salida es de ocho de la mañana a tres de la tarde. Encontré seis sillas disponibles. Consultar disponibilidad no reserva un asiento.',
 '04_aclaracion': 'Me falta la ciudad de salida. ¿Querés viajar desde Bucaramanga o desde Girón? Podés decir la ciudad o escribirla.',
 '05_mediodia_y_dinero': 'La llegada es a mediodía. El presupuesto total del grupo es de noventa mil pesos colombianos, no noventa mil por persona.',
}


def write_json(path, obj):
    with path.open('x') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write('\n')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def generate():
    import numpy as np
    SAMPLES.mkdir(exist_ok=False)
    cases=[]
    for i, (key, text, slots, idiom) in enumerate(CASES):
        clean=SAMPLES/f'{key}-clean.wav'
        subprocess.run(['espeak-ng','-v','es-419','-s',str(150+20*(i%2)),'-w',str(clean),'--',text],check=True)
        with wave.open(str(clean)) as f:
            params=f.getparams()
            signal=np.frombuffer(f.readframes(f.getnframes()), dtype='<i2').astype(np.float64)
        assert params.nchannels==1 and params.sampwidth==2 and signal.size
        rng=np.random.default_rng(20261211+i)
        # Smooth random noise to mimic a moderate ambient bed; not a real room recording.
        bed=np.convolve(rng.normal(size=signal.size),np.ones(31)/31,mode='same')
        active=np.abs(signal)>250
        rms=np.sqrt(np.mean(signal[active]**2))
        bed*=rms/(np.sqrt(np.mean(bed[active]**2)) * 10**(12/20))
        mix=signal+bed
        mix*=min(1., 32760/max(abs(mix)))  # Prevent hard clipping without changing mixture SNR.
        noisy=SAMPLES/f'{key}-noise12.wav'
        with wave.open(str(noisy),'wb') as w:
            w.setparams(params)
            w.writeframes(np.rint(mix).astype('<i2').tobytes())
        for path,condition in ((clean,'clean'),(noisy,'noise12')):
            cases.append(dict(id=key,condition=condition,reference=text,slots=slots,regional=idiom,
                              file=path.name,sha256=digest(path),duration_s=params.nframes/params.framerate))
    write_json(SAMPLES/'manifest.json',dict(source='espeak-ng es-419, 150/170 wpm, synthetic; RNG 20261211 + case index',
                noise='12 dB SNR measured on active speech; artificial low-pass noise',cases=cases))
    write_json(ROOT/'answers-fictional.json',ANSWERS)
    print(f'{len(cases)} synthetic WAVs, {sum(c["duration_s"] for c in cases):.1f} audio seconds')


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD',text.casefold()) if unicodedata.category(c)!='Mn')


def tokens(text):
    return re.findall(r'[a-z0-9]+', fold(text))


def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):
            current.append(min(current[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=current
    return row[-1]


def snapshot():
    r=resource.getrusage(resource.RUSAGE_SELF)
    return perf_counter(), r.ru_utime+r.ru_stime, r.ru_maxrss/1024


def timings(begin,end):
    return dict(wall_s=end[0]-begin[0],cpu_s=end[1]-begin[1],peak_rss_mib=end[2])


def quantiles(records):
    wall=sorted(r['wall_s'] for r in records)
    return dict(p50_ms=1000*statistics.median(wall),p95_ms=1000*wall[math.ceil(.95*len(wall))-1],
                cpu_s=sum(r['cpu_s'] for r in records),wall_s=sum(wall),peak_rss_mib=max(r['peak_rss_mib'] for r in records),
                average_cores=sum(r['cpu_s'] for r in records)/sum(wall))


def stt(key):
    import ctranslate2
    from faster_whisper import WhisperModel
    assert 'int8' in ctranslate2.get_supported_compute_types('cpu')
    start=snapshot()
    model=WhisperModel(str(ROOT/'models'/f'whisper-{key}'),device='cpu',compute_type='int8',cpu_threads=4,num_workers=1,local_files_only=True)
    load=timings(start,snapshot())
    records=[]
    for r in json.loads((SAMPLES/'manifest.json').read_text())['cases']:
        path=SAMPLES/r['file']
        assert digest(path)==r['sha256']
        begin=snapshot()
        segments,_=model.transcribe(str(path),language='es',beam_size=5,vad_filter=False,condition_on_previous_text=False,temperature=0)
        actual=' '.join(seg.text.strip() for seg in segments).strip()
        metrics=timings(begin,snapshot())
        ref, hyp=tokens(r['reference']),tokens(actual)
        a,b=''.join(ref),''.join(hyp)  # CER excludes spaces, punctuation, case and diacritics.
        slots={name:bool(re.search(r'(?<!\w)(?:'+pattern+r')(?!\w)',fold(actual))) for name,pattern in r['slots'].items()}
        regional=None if not r['regional'] else r['regional'] in tokens(actual)
        row=r | metrics | dict(transcript=actual,word_errors=distance(ref,hyp),words=len(ref),char_errors=distance(a,b),
                              chars=len(a),observed_slots=slots,semantic_all=all(slots.values()),regional_match=regional)
        records.append(row)
        print(key,row['id'],row['condition'],f"{row['wall_s']:.2f}s",row['semantic_all'],actual,flush=True)
    summary={}
    for condition in ('clean','noise12','all'):
        rows=[r for r in records if condition=='all' or r['condition']==condition]
        fields=Counter(k for r in rows for k in r['observed_slots'])
        matches=Counter(k for r in rows for k,yes in r['observed_slots'].items() if yes)
        summary[condition]=quantiles(rows) | dict(cases=len(rows),wer=sum(r['word_errors'] for r in rows)/sum(r['words'] for r in rows),
            cer=sum(r['char_errors'] for r in rows)/sum(r['chars'] for r in rows),semantic_cases=sum(r['semantic_all'] for r in rows),
            regional_matches=sum(r['regional_match'] is True for r in rows),regional_cases=sum(r['regional_match'] is not None for r in rows),
            slots={k:[matches[k],v] for k,v in fields.items()},rtf=sum(r['wall_s'] for r in rows)/sum(r['duration_s'] for r in rows))
    write_json(REPORTS/f'stt-{key}.json',dict(engine='faster-whisper',model=key,device='cpu',compute_type='int8',load=load,summary=summary,observations=records))
    print('summary',key,json.dumps(summary['all']),flush=True)


def tts(key):
    import numpy as np
    import onnxruntime as ort
    from piper_tts import PiperVoice
    from piper_tts.config import PiperConfig
    output=LISTEN/key
    output.mkdir(parents=True,exist_ok=False)
    model=ROOT/'models'/key/(key+'.onnx')
    start=snapshot()
    # Explicit ONNX thread counts: its default thread pool may set its own affinity.
    options=ort.SessionOptions()
    options.intra_op_num_threads=4
    options.inter_op_num_threads=1
    options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    session=ort.InferenceSession(str(model),sess_options=options,providers=['CPUExecutionProvider'])
    voice=PiperVoice(session=session,config=PiperConfig.from_dict(json.loads(model.with_suffix('.onnx.json').read_text())))
    load=timings(start,snapshot())
    execution=voice.session.get_providers()
    assert execution==['CPUExecutionProvider'], execution
    records=[]
    for name,text in json.loads((ROOT/'answers-fictional.json').read_text()).items():
        path=output/(name+'.wav')
        begin=snapshot()
        with wave.open(str(path),'wb') as wav:
            voice.synthesize_wav(text,wav)
        result=timings(begin,snapshot())
        with wave.open(str(path)) as wav:
            assert wav.getnframes()>0 and wav.getsampwidth()==2 and wav.getnchannels()==1
            samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype='<i2').astype(np.int32)
            result|=dict(duration_s=wav.getnframes()/wav.getframerate(),sample_rate=wav.getframerate(),
                         clipped_samples=int(np.count_nonzero(abs(samples)>=32767)))
        records.append(result|dict(id=name,text=text,sha256=digest(path),file=str(path.relative_to(ROOT))))
    summary=quantiles(records)|dict(rtf=sum(r['wall_s'] for r in records)/sum(r['duration_s'] for r in records),
                                    clipped_samples=sum(r['clipped_samples'] for r in records))
    write_json(REPORTS/f'tts-controlled-{key}.json',dict(engine='piper',model=key,providers=execution,intra_op_threads=4,inter_op_threads=1,load=load,summary=summary,observations=records))
    print('summary',key,json.dumps(summary),flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['generate','stt','tts'])
    parser.add_argument('target',nargs='?')
    args=parser.parse_args()
    if args.command=='generate':
        generate()
        return
    REPORTS.mkdir(exist_ok=True)
    # Explicit CPU budget for both engines, in their own processes.
    allowed=sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0,set(allowed[:4]))
    print('CPU affinity:', sorted(os.sched_getaffinity(0)), flush=True)
    if args.command=='stt' and args.target in {'base','small'}:
        stt(args.target)
    elif args.command=='tts' and args.target in {'es_MX-ald-medium','es_ES-davefx-medium'}:
        tts(args.target)
    else:
        parser.error('unknown target')


if __name__=='__main__':
    assert distance('hola','sola')==1 and distance([],['uno','dos'])==2 and tokens('¡Ábrego!')==['abrego']
    main()
