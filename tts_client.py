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
from text_processor import prepare_text
from airport_rules import find_warnings

OUTPUT_DIR = Path(__file__).resolve().parent / "output_wavs"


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
    except URLError as error:
        raise RuntimeError(f"Сервис недоступен: {error.reason}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    config_path = Path(__file__).with_name("config.local.json")
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    parser.add_argument("--base-url", default=os.environ.get("TTS_BASE_URL") or config.get("base_url") or "http://localhost:8017")
    commands = parser.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("catalog", help="Сохранить каталог моделей")
    catalog.add_argument("--output", type=Path, default=Path("catalog.json"))
    submit = commands.add_parser("submit", help="Создать одно задание")
    submit.add_argument("--model-id", required=True)
    submit.add_argument("--speaker", required=True)
    submit.add_argument("--mode", default="speaker")
    submit.add_argument("--dtype", default="float32")
    submit.add_argument("--speech-rate", type=float, default=1.0)
    submit.add_argument("--text", default="Рейс из Череповц+а. Посадка у выхода номер один.")
    submit.add_argument("--output", type=Path)
    submit.add_argument("--preview", action="store_true", help="Показать подготовленный текст без отправки")
    synthesis = commands.add_parser("synthesize", parents=[submit], add_help=False,
                                     help="Отправить текст, дождаться результата и скачать WAV")
    synthesis.add_argument("--wait-timeout", type=float, default=300,
                           help="Сколько секунд ждать готовности (по умолчанию 300)")
    status = commands.add_parser("status", help="Проверить задание")
    status.add_argument("job_id")
    status.add_argument("--output", type=Path, default=Path("job.json"))
    audio = commands.add_parser("audio", help="Скачать вариант WAV из задания")
    audio.add_argument("job_id")
    audio.add_argument("variant", help="Точное значение варианта из ответа сервиса")
    audio.add_argument("--output", type=Path, default=Path("announcement.wav"))
    args = parser.parse_args()
    if args.command in ("submit", "synthesize") and args.output is None:
        args.output = Path("announcement.wav" if args.command == "synthesize" else "submission.json")
    if args.command == "catalog":
        raw = request(args.base_url, "/api/catalog")
    elif args.command in ("submit", "synthesize"):
        if args.command == "synthesize" and (not math.isfinite(args.wait_timeout) or args.wait_timeout <= 0):
            parser.error("Время ожидания должно быть положительным конечным числом.")
        if not 1 <= len(args.text) <= 1000:
            parser.error("Текст должен содержать от 1 до 1000 символов.")
        if not 0.7 <= args.speech_rate <= 1.3:
            parser.error("Для Vosk 0.9 темп должен быть от 0.7 до 1.3.")
        # Формат «+» подключён пока только для проверенного Vosk 0.9.
        text = prepare_text(args.text) if args.model_id == "lab:vosk-ru-0.9" else args.text
        if len(text) > 1000:
            parser.error("После добавления ударений текст превышает 1000 символов.")
        print(f"Исходный текст: {args.text}")
        print(f"Текст для сервера: {text}")
        for warning in find_warnings(text):
            print(f"Предупреждение: {warning}", file=sys.stderr)
        if args.preview:
            return
        payload = {
            "model_id": args.model_id,
            "speaker": args.speaker,
            "mode": args.mode,
            "dtype": args.dtype,
            "text": text,
            "language": "ru",
            "seed": 42,
            "auto_stress": True,
            "asr_check": False,
            "parameters": {"speech_rate": args.speech_rate},
            "rvc_voice": None,
        }
        raw = request(args.base_url, "/api/jobs", payload)
        if args.command == "synthesize":
            job = json.loads(raw)
            job_id = job.get("id")
            if not isinstance(job_id, str) or not job_id:
                raise RuntimeError("Сервер не вернул идентификатор задания.")
            print(f"Задание: {job_id}")
            job_path = "/api/jobs/" + quote(job_id, safe="")
            deadline = time.monotonic() + args.wait_timeout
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
                job = json.loads(request(args.base_url, job_path))
            audio_path = job.get("original_audio_url") or job.get("audio_url")
            if not isinstance(audio_path, str) or not audio_path.startswith(job_path + "/audio/"):
                raise RuntimeError(f"Задание {job_id} готово, но сервер не вернул ожидаемый путь WAV.")
            save_wav(request(args.base_url, audio_path), args.output)
            return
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

