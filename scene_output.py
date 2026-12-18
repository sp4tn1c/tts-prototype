"""Хранение отдельных версий озвучки сцен."""
import hashlib
import json
from datetime import datetime, timezone
from importlib.metadata import distributions
from pathlib import Path

from audio_assembler import read_pcm


def dictionary_snapshot(directory):
    """Фиксировать содержимое словарей до отправки задания, без локальных путей."""
    files = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(directory.glob("*.json"))
    }
    if not files:
        raise ValueError("Не найдены словари для подготовки сцены.")
    local = Path(__file__).resolve().with_name(".video_deps")
    packages = distributions(path=[str(local)]) if local.is_dir() else distributions()
    versions = {
        dist.metadata["Name"]: dist.version for dist in packages
        if dist.metadata["Name"].lower().replace("_", "-") in
        {"pymorphy3", "pymorphy3-dicts-ru", "num2words"}
    }
    manifest = {"files": files, "packages": versions}
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    return {
        "dictionary_version": "sha256:" + hashlib.sha256(encoded).hexdigest(),
        "dictionary_manifest": manifest,
    }


def recording_metadata(raw, metadata):
    (_, _, rate), _, frames = read_pcm(raw)
    return {
        **metadata,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": frames / rate,
    }


def save_scene(raw, output_dir, scene_number, metadata):
    details = recording_metadata(raw, metadata)

    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"scene_{scene_number:03d}_v"
    versions = [
        path.stem[len(prefix):]
        for path in output_dir.glob(f"{prefix}*")
        if path.suffix in (".wav", ".json")
    ]
    version = max((int(value) for value in versions if value.isdecimal()), default=0) + 1
    while True:
        stem = f"{prefix}{version:03d}"
        wav_path = output_dir / f"{stem}.wav"
        json_path = output_dir / f"{stem}.json"
        if not json_path.exists():
            try:
                wav_file = wav_path.open("xb")
            except FileExistsError:
                pass
            else:
                break
        version += 1

    data = {
        **details,
        "scene_number": scene_number,
        "version": version,
        "wav_path": wav_path.name,
    }
    metadata_created = False
    try:
        with wav_file:
            wav_file.write(raw)
        with json_path.open("x", encoding="utf-8") as output:
            metadata_created = True
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.write("\n")
    except Exception:
        wav_path.unlink(missing_ok=True)
        if metadata_created:
            json_path.unlink(missing_ok=True)
        raise
    return wav_path, json_path, data
