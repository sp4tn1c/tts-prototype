#!/usr/bin/env python3
"""Минимальный клиент сервиса TTS 8017. Python 3, без зависимостей."""
import argparse
import json
import sys
import time
import math
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from text_processor import DICTIONARY_PATH, prepare_text, prepare_video_text
from scene_output import dictionary_snapshot, save_scene
from airport_rules import find_warnings
from audio_assembler import assemble_wavs
from text_segments import TEXT_LIMIT, split_text

OUTPUT_DIR = Path(__file__).resolve().parent / "output_wavs"
DEFAULT_MODEL = "lab:vosk-ru-0.9"
# Голоса из каталога Vosk ru 0.9. Сцены доступны только для этой модели.
VOSK_VOICES = {"0": "female_0", "1": "female_1", "2": "female_2",
               "3": "male_0", "4": "male_1"}


def configured_base_url():
    config_path = Path(__file__).with_name("config.local.json")
    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    return os.environ.get("TTS_BASE_URL") or config.get("base_url") or "http://localhost:8017"


def synthesis_payload(text, *, model_id=DEFAULT_MODEL, speaker="0", mode="speaker",
                      dtype="float32", speech_rate=1.0):
    return {
        "model_id": model_id,
        "speaker": speaker,
        "mode": mode,
        "dtype": dtype,
        "text": text,
        "language": "ru",
        "seed": 42,
        "auto_stress": True,
        "asr_check": False,
        "parameters": {"speech_rate": speech_rate},
        "rvc_voice": None,
    }


class TTSConnectionError(RuntimeError):
    """Ошибка соединения при обращении к TTS."""


def request(base, path, payload=None):
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json, audio/wav"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base.rstrip("/") + path, data=body, headers=headers)
    try:
        with urlopen(req, timeout=30) as response:
            return response.read()
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {detail}") from error
    except (URLError, TimeoutError, ConnectionError) as error:
        reason = getattr(error, "reason", error)
        raise TTSConnectionError(f"Сервис недоступен: {reason}") from error


def read_with_retry(base_url, path, *, deadline=None):
    for attempt in range(3):
        try:
            return request(base_url, path)
        except TTSConnectionError:
            remaining = deadline - time.monotonic() if deadline is not None else 1
            if attempt == 2 or remaining <= 0:
                raise
            time.sleep(min(1, remaining))


def synthesize_part(base_url, payload, wait_timeout):
    raw = request(base_url, "/api/jobs", payload)
    job = json.loads(raw)
    job_id = job.get("id")
    if not isinstance(job_id, str) or not job_id:
        raise RuntimeError("Сервер не вернул идентификатор задания.")
    print(f"Задание: {job_id}")
    job_path = "/api/jobs/" + quote(job_id, safe="")
    deadline = time.monotonic() + wait_timeout
    previous = None
    while True:
        state = job.get("status")
        if state != previous:
            print(f"Состояние: {state} — {job.get('stage', '')}")
            previous = state
        if state == "succeeded":
            break
        if state in ("failed", "cancelled", "canceled"):
            raise RuntimeError(f"Задание {job_id}: {state}. {job.get('error') or job.get('stage', '')}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Истекло время ожидания. Задание {job_id} остаётся на сервере; проверьте его командой status.")
        time.sleep(min(1, remaining))
        job = json.loads(read_with_retry(base_url, job_path, deadline=deadline))
    audio_path = job.get("original_audio_url") or job.get("audio_url")
    if not isinstance(audio_path, str) or not audio_path.startswith(job_path + "/audio/"):
        raise RuntimeError(f"Задание {job_id} готово, но сервер не вернул ожидаемый путь WAV.")
    return job_id, read_with_retry(base_url, audio_path)


def synthesize_chunks(base_url, payload, chunks, *, wait_timeout=300, pause_ms=300):
    rendered = [
        synthesize_part(base_url, {**payload, "text": chunk}, wait_timeout)
        for chunk in chunks
    ]
    vosk = payload.get("model_id") == DEFAULT_MODEL
    if len(rendered) == 1 and not vosk:
        audio = rendered[0][1]
    else:
        audio = assemble_wavs((audio for _, audio in rendered), pause_ms, trim_edges=vosk)
    return audio, [job_id for job_id, _ in rendered]


def generation_metadata(original, payload, chunks, job_ids, timecodes, snapshot, split, pause_ms):
    """Общие настройки результата для терминала и браузера."""
    return {
        "original_text": original,
        "prepared_text": payload["text"],
        "timecodes": timecodes,
        **snapshot,
        "model_id": payload["model_id"],
        "model_version": payload["model_id"].rsplit("-", 1)[-1],
        "speaker": payload["speaker"],
        "voice": VOSK_VOICES.get(payload["speaker"], payload["speaker"]),
        "speech_rate": payload["parameters"]["speech_rate"],
        "generation_settings": {k: v for k, v in payload.items() if k != "text"},
        "split": split,
        "requested_pause_ms": pause_ms,
        "pause_count": len(chunks) - 1,
        "job_id": job_ids[0],
        "job_ids": job_ids,
        "fragments": chunks,
        "pause_ms": pause_ms if len(chunks) > 1 else 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=configured_base_url())
    commands = parser.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("catalog", help="Сохранить каталог моделей")
    catalog.add_argument("--output", type=Path, default=Path("catalog.json"))
    submit = commands.add_parser("submit", help="Создать одно задание")
    submit.add_argument("--model-id", required=True)
    submit.add_argument("--speaker", help="ID голоса (для Vosk 0.9 по умолчанию 0 — female_0)")
    submit.add_argument("--mode", default="speaker")
    submit.add_argument("--dtype", default="float32")
    submit.add_argument("--speech-rate", type=float, default=1.0)
    submit.add_argument("--text", default="Рейс из Череповц+а. Посадка у выхода номер один.")
    submit.add_argument("--output", type=Path)
    submit.add_argument("--preview", action="store_true", help="Показать подготовленный текст без отправки")
    submit.add_argument("--video", action="store_true", help="Подготовить реплику из сценария ролика")
    synthesis = commands.add_parser("synthesize", parents=[submit], add_help=False,
                                     help="Отправить текст, дождаться результата и скачать WAV")
    synthesis.add_argument("--wait-timeout", type=float, default=300,
                           help="Сколько секунд ждать готовности (по умолчанию 300)")
    synthesis.add_argument("--scene", type=int, help="Номер сцены для сохранения с версией (требуется --video)")
    synthesis.add_argument("--split", action="store_true", help="Озвучить каждое предложение отдельно")
    synthesis.add_argument("--pause-ms", type=int, default=300, help="Пауза между фрагментами, 0–5000 мс (по умолчанию 300)")
    status = commands.add_parser("status", help="Проверить задание")
    status.add_argument("job_id")
    status.add_argument("--output", type=Path, default=Path("job.json"))
    audio = commands.add_parser("audio", help="Скачать вариант WAV из задания")
    audio.add_argument("job_id")
    audio.add_argument("variant", help="Точное значение варианта из ответа сервиса")
    audio.add_argument("--output", type=Path, default=Path("announcement.wav"))
    args = parser.parse_args()
    scene = getattr(args, "scene", None)
    if scene is not None:
        if not args.video or scene < 1:
            parser.error("--scene требует --video и положительный номер сцены.")
        if args.output is not None:
            parser.error("При --scene имя WAV задаётся номером и версией сцены.")
    if args.command in ("submit", "synthesize") and args.output is None:
        args.output = Path("announcement.wav" if args.command == "synthesize" else "submission.json")
    if args.command == "catalog":
        raw = request(args.base_url, "/api/catalog")
    elif args.command in ("submit", "synthesize"):
        if args.speaker is None:
            if args.model_id != "lab:vosk-ru-0.9":
                parser.error("Для этой модели укажите --speaker.")
            args.speaker = "0"
        if args.command == "synthesize" and (not math.isfinite(args.wait_timeout) or args.wait_timeout <= 0):
            parser.error("Время ожидания должно быть положительным конечным числом.")
        if not args.text.strip():
            parser.error("Введите текст для озвучки.")
        if args.command == "synthesize" and not 0 <= args.pause_ms <= 5000:
            parser.error("Пауза должна быть от 0 до 5000 мс.")
        if not 0.7 <= args.speech_rate <= 1.3:
            parser.error("Для Vosk 0.9 темп должен быть от 0.7 до 1.3.")
        # Формат «+» подключён пока только для проверенного Vosk 0.9.
        if args.video:
            if args.model_id != "lab:vosk-ru-0.9":
                parser.error("Режим --video сейчас поддерживает Vosk 0.9.")
            if scene is not None:
                snapshot = dictionary_snapshot(DICTIONARY_PATH)
            text, timecodes = prepare_video_text(args.text)
            if scene is not None and snapshot != dictionary_snapshot(DICTIONARY_PATH):
                parser.error("Словари изменились во время обработки. Повторите озвучку.")
            if timecodes:
                print("Таймкоды: " + ", ".join(timecodes))
        else:
            text = prepare_text(args.text) if args.model_id == "lab:vosk-ru-0.9" else args.text
        if args.command == "synthesize":
            chunks = split_text(text, each_sentence=args.split)
        elif len(text) > TEXT_LIMIT:
            parser.error("Для текста длиннее 1000 символов используйте synthesize.")
        print(f"Исходный текст: {args.text}")
        print(f"Текст для сервера: {text}")
        for warning in find_warnings(text):
            print(f"Предупреждение: {warning}", file=sys.stderr)
        if args.model_id == "lab:vosk-ru-0.9" and find_warnings(text, include_caps=False):
            parser.error("Исправьте указанные фрагменты перед озвучкой.")
        if args.command == "synthesize" and len(chunks) > 1:
            print(f"Фрагментов: {len(chunks)}. Пауза между ними: {args.pause_ms} мс.")
            for index, chunk in enumerate(chunks, start=1):
                print(f"  {index} ({len(chunk)} симв.): {chunk}")
        if args.preview:
            return
        payload = synthesis_payload(
            text, model_id=args.model_id, speaker=args.speaker, mode=args.mode,
            dtype=args.dtype, speech_rate=args.speech_rate,
        )
        if args.command == "synthesize":
            raw_audio, job_ids = synthesize_chunks(
                args.base_url, payload, chunks,
                wait_timeout=args.wait_timeout, pause_ms=args.pause_ms,
            )
            if scene is None:
                save_wav(raw_audio, args.output)
            else:
                details = generation_metadata(args.text, payload, chunks, job_ids, timecodes,
                                              snapshot, args.split, args.pause_ms)
                wav_path, json_path, metadata = save_scene(raw_audio, OUTPUT_DIR, scene, details)
                print(f"WAV сохранён: {wav_path} ({metadata['duration_seconds']:.2f} с)")
                print(f"Метаданные сохранены: {json_path}")
            return
        raw = request(args.base_url, "/api/jobs", payload)
    elif args.command == "status":
        raw = request(args.base_url, "/api/jobs/" + quote(args.job_id, safe=""))
    else:
        jid = quote(args.job_id, safe="")
        variant = quote(args.variant, safe="")
        raw = request(args.base_url, f"/api/jobs/{jid}/audio/{variant}.wav")
        save_wav(raw, args.output)
        return
    data = json.loads(raw)
    formatted = json.dumps(data, ensure_ascii=False, indent=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(formatted + "\n", encoding="utf-8")
    print(formatted)
    print(f"Ответ сохранён: {args.output.resolve()}")


def save_wav(raw, output):
    if not (raw[:4] in (b"RIFF", b"RF64") and raw[8:12] == b"WAVE"):
        raise RuntimeError("Ответ сервиса не является WAV. Проверьте готовность задания и variant.")
    # Любое имя --output сохраняем внутри папки аудио проекта.
    output = OUTPUT_DIR / output.name
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw)
    print(f"WAV сохранён: {output.resolve()}")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)

