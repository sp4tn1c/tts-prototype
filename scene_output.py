"""Хранение отдельных версий озвучки сцен."""
import json

from audio_assembler import read_pcm


def save_scene(raw, output_dir, scene_number, metadata):
    (_, _, rate), _, frames = read_pcm(raw)
    duration = frames / rate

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
        **metadata,
        "scene_number": scene_number,
        "version": version,
        "duration_seconds": duration,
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
