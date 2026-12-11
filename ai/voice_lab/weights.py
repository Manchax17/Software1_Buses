"""Resolve public pinned manifests first, then download and verify only selected files."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
import json
from pathlib import Path
import shutil
import subprocess
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
HUB = 'https://huggingface.co'
CAP = 3 * 1024**3
STT_FILES = ('config.json', 'model.bin', 'tokenizer.json', 'vocabulary.txt', 'README.md')
TARGETS = [
    ('whisper-base','Systran/faster-whisper-base','ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66','',STT_FILES),
    ('whisper-small','Systran/faster-whisper-small','536b0662742c02347bc0e980a01041f333bce120','',STT_FILES),
]
for language, speaker in [('es_MX','ald'),('es_ES','davefx')]:
    voice = f'{language}-{speaker}-medium'
    TARGETS.append((voice,'rhasspy/piper-voices','b955d4c0b44d917ff51af8cd5710545f874ccc54',
                    f'es/{language}/{speaker}/medium',
                    (f'{voice}.onnx',f'{voice}.onnx.json','MODEL_CARD')))


def fetch(url, timeout=20):
    return urlopen(Request(url, headers={'Accept-Encoding': 'identity', 'User-Agent': 'TransPamplona-local-voice-lab'}), timeout=timeout)


def preflight(target):
    key, repo, rev, directory, files = target
    uri = f'{HUB}/api/models/{repo}'
    with fetch(f'{uri}/revision/{rev}') as answer:
        info = json.load(answer)
    if info['sha'] != rev:
        raise ValueError(f'{repo}: revision mismatch')
    license_tag = info.get('cardData', {}).get('license')
    if license_tag != 'mit':
        raise ValueError(f'{repo}: unexpected repository license metadata {license_tag}')
    with fetch(f'{uri}/tree/{rev}' + (f'/{directory}' if directory else '')) as answer:
        tree = {Path(row['path']).name: row for row in json.load(answer)}
    if directory:
        with fetch(f'{HUB}/{repo}/raw/{rev}/{directory}/MODEL_CARD') as answer:
            card = answer.read(20_000).decode()
        expected = 'CC0' if 'davefx' in key else 'unlicense.org'
        if expected not in card or 'rdh base model' not in card:
            raise ValueError(f'{key}: voice provenance not verified')
    result = []
    for name in files:
        row = tree[name]
        lfs = row.get('lfs')
        algorithm, digest = ('sha256', lfs['oid']) if lfs else ('git-blob-sha1', row['oid'])
        if algorithm == 'sha256' and int(lfs['size']) != int(row['size']):
            raise ValueError(f'{key}/{name}: inconsistent metadata sizes')
        result.append(dict(key=key, repo=repo, revision=rev, filename=name, source_path=row['path'],
                           repository_license=license_tag, size=row['size'], algorithm=algorithm, digest=digest))
    return result


def download(item):
    folder = ROOT / 'models' / item['key']
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / item['filename']
    temporary = final.with_suffix(final.suffix + '.part')
    h = sha256()
    git = sha1(f"blob {item['size']}\0".encode())
    size = 0
    url=f"{HUB}/{item['repo']}/resolve/{item['revision']}/{quote(item['source_path'])}"
    try:
        with fetch(url, 90) as response, temporary.open('xb') as output:
            for block in iter(lambda: response.read(1024*1024), b''):
                size += len(block)
                if size > item['size']:
                    raise ValueError(f'{final.name}: response exceeds frozen size')
                output.write(block)
                h.update(block)
                git.update(block)
        observed = h.hexdigest() if item['algorithm']=='sha256' else git.hexdigest()
        if size!=item['size'] or observed!=item['digest']:
            raise ValueError(f'{item["key"]}/{final.name}: expected {item["size"]} bytes {item["digest"]}, got {size} bytes {observed}')
        temporary.rename(final)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    print(f'{item["key"]}/{final.name}: {size} B, hash OK', flush=True)
    return item | {'local_sha256': h.hexdigest(), 'local_file': str(final.relative_to(ROOT))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('phase', choices=['plan','download'])
    mode=ap.parse_args().phase
    plan=ROOT/'weights-plan.json'
    if mode=='plan':
        with ThreadPoolExecutor(max_workers=4) as pool:
            entries=[file for group in pool.map(preflight,TARGETS) for file in group]
        with plan.open('x') as f:
            json.dump(entries,f,indent=2)
        for key,*_ in TARGETS:
            print(key, sum(e['size'] for e in entries if e['key']==key),'bytes (pinned files plus metadata)')
        return
    entries=json.loads(plan.read_text())
    current=int(subprocess.check_output(['du','-sB1',str(ROOT)],text=True).split()[0])
    needed=sum(e['size'] for e in entries)
    if current+needed+64*1024**2 > CAP or shutil.disk_usage(ROOT).free < needed+64*1024**2:
        raise SystemExit(f'Budget refused: current={current} weights={needed} cap={CAP}, 64 MiB headroom required')
    with ThreadPoolExecutor(max_workers=2) as pool:
        observed=list(pool.map(download,entries))
    with (ROOT/'weights-verified.json').open('x') as f:
        json.dump(observed,f,indent=2)


if __name__=='__main__':
    main()
