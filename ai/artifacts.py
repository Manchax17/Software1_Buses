"""Copia checkpoints verificados al laboratorio local, sin tocar el origen."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

FILES = ("adapter_model.safetensors", "adapter_config.json", "metrics.json", "training.pt")


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def save(args) -> Path:
    target = args.lab.resolve() / args.name
    if target.exists() or target.is_symlink():
        raise ValueError("El destino ya existe; elegir otro nombre")
    if target.is_relative_to(args.source.resolve()):
        raise ValueError("El laboratorio no debe estar dentro de la corrida original")
    config = json.loads((args.source / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads(args.report.read_text(encoding="utf-8"))
    if config != report["manifest"] or not report["observations"]:
        raise ValueError("El informe no corresponde al manifiesto de entrenamiento")
    paths = {Path("dependencies.lock"): args.lock}
    steps = set()
    for row in report["observations"]:
        step = row["step"]
        if type(step) is not int or step < 1 or step in steps:
            raise ValueError("Paso de checkpoint inválido o duplicado")
        steps.add(step)
        directory = Path(f"checkpoint-{step:03d}")
        if sha(args.source / directory / FILES[0]) != row["adapter_sha256"]:
            raise ValueError(f"Huella de adaptador distinta al informe: {directory}")
        for name in FILES:
            paths[directory / name] = args.source / directory / name
    hashes = {str(name): sha(path) for name, path in paths.items()}
    manifest = {
        "model": report["model"], "revision": report["revision"], "commit": args.commit,
        "dataset_version": args.dataset, "training": config, "results": report["observations"],
        "dependencies_lock": "dependencies.lock", "files": hashes,
    }
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with TemporaryDirectory(prefix=".staging-", dir=target.parent) as staging:
        partial = Path(staging) / "run"
        partial.mkdir(mode=0o700)
        for name, source in paths.items():
            output = partial / name
            output.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, output)
            if sha(output) != hashes[str(name)]:
                raise ValueError(f"El origen cambió al copiar: {name}")
        (partial / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if target.exists() or target.is_symlink():
            raise ValueError("El destino ya existe; elegir otro nombre")
        partial.rename(target)
    return target / "manifest.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Directorio de la corrida local")
    parser.add_argument("--report", required=True, type=Path, help="Informe con manifiesto y huellas de adaptadores")
    parser.add_argument("--lock", required=True, type=Path, help="Lockfile del entorno usado en la corrida")
    parser.add_argument("--lab", type=Path, default=Path(".ai-lab"), help="Raíz persistente del laboratorio fuera de Git")
    parser.add_argument("--name", required=True, help="Nombre nuevo para la corrida en el laboratorio")
    parser.add_argument("--dataset", required=True, help="Versión del conjunto de entrenamiento")
    parser.add_argument("--commit", required=True, help="SHA completo del código de entrenamiento")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}", args.name) or not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("Nombre del laboratorio o SHA de código inválidos")
    try:
        print(save(args))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(2, f"Copia rechazada: {error}\n")


if __name__ == "__main__":
    main()
