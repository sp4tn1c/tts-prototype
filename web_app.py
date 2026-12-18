"""Страница синтеза речи для локального запуска или внутреннего прокси."""
import argparse
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from airport_rules import find_warnings
from scene_output import dictionary_snapshot, recording_metadata, save_scene
from text_processor import DICTIONARY_PATH, prepare_text, prepare_video_text
from text_segments import split_text
from tts_client import (OUTPUT_DIR, VOSK_VOICES, configured_base_url, generation_metadata,
                        synthesis_payload, synthesize_chunks)


PAGE = Path(__file__).with_name("web_interface.html")
MAX_REQUEST_BYTES = 65536


def parse_origin(value):
    try:
        url = urlsplit(value)
        port = url.port
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or url.path not in ("", "/")
                or "?" in value or "#" in value
                or any(char.isspace() for char in value)):
            raise ValueError
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Укажите полный адрес страницы без пути, например https://tts.company.example."
        ) from error
    default_port = 443 if url.scheme == "https" else 80
    host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
    if port is not None and port != default_port:
        host += f":{port}"
    return f"{url.scheme}://{host}", host


def web_options(data):
    speaker = data.get("speaker", "0")
    rate = data.get("speech_rate", 1.0)
    split = data.get("split", False)
    pause = data.get("pause_ms", 300)
    scene = data.get("scene")
    if not isinstance(speaker, str) or speaker not in VOSK_VOICES:
        raise ValueError("Выберите голос из списка.")
    if type(rate) not in (int, float) or not 0.7 <= rate <= 1.3 or abs(round(rate*20) - rate*20) > 1e-8:
        raise ValueError("Темп речи должен быть от 0,7 до 1,3 с шагом 0,05.")
    if type(split) is not bool:
        raise ValueError("Проверьте настройку разделения предложений.")
    if type(pause) is not int or not 0 <= pause <= 5000:
        raise ValueError("Пауза должна быть от 0 до 5000 мс.")
    if scene is not None and (data.get("mode") != "video" or type(scene) is not int
                              or not 1 <= scene <= 9007199254740991):
        raise ValueError("Для ролика укажите целый положительный номер сцены.")
    return speaker, rate, split, pause, scene


def result_parts(raw, metadata):
    """Один HTTP-ответ для пары файлов, без публичных ссылок на записи."""
    boundary = secrets.token_hex(24)
    body = bytearray()
    for name, kind, content in (
        ("metadata", "application/json", json.dumps(metadata, ensure_ascii=False, indent=2).encode()),
        ("audio", "audio/wav", raw),
    ):
        body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                     f'filename="{name}"\r\nContent-Type: {kind}\r\n\r\n').encode())
        body.extend(content)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return f"multipart/form-data; boundary={boundary}", body


class VoiceHandler(BaseHTTPRequestHandler):
    def request_host(self):
        return self.headers.get("Host", "").lower()

    def respond(self, status, media_type, body):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def problem(self, status, message):
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.respond(status, "application/json; charset=utf-8", body)

    def do_GET(self):
        if self.request_host() not in self.server.allowed_origins:
            self.problem(403, "Откройте интерфейс по настроенному адресу.")
        elif self.path != "/":
            self.problem(404, "Страница не найдена.")
        else:
            self.respond(200, "text/html; charset=utf-8", PAGE.read_bytes())

    def do_POST(self):
        host = self.request_host()
        origin = self.headers.get("Origin")
        allowed = self.server.allowed_origins.get(host)
        if allowed is None or (origin != allowed and not (
            origin is None and host in self.server.local_hosts
        )):
            self.problem(403, "Откройте страницу озвучки по настроенному адресу.")
            return
        if self.path != "/api/synthesize":
            self.problem(404, "Запрос не найден.")
            return
        if self.headers.get_content_type() != "application/json":
            self.problem(415, "Ожидается запрос в формате JSON.")
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_REQUEST_BYTES:
                raise ValueError("Проверьте размер текста для озвучки.")
            data = json.loads(self.rfile.read(size))
        except (ValueError, TimeoutError):
            self.problem(400, "Не удалось прочитать запрос. Проверьте размер текста.")
            return

        try:
            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise ValueError("Введите текст для озвучки.")
            speaker, rate, split, pause, scene = web_options(data)
            snapshot = dictionary_snapshot(DICTIONARY_PATH)
            timecodes = []
            mode = data.get("mode", "airport")
            if mode == "video":
                text, timecodes = prepare_video_text(data["text"])
            elif mode == "airport":
                text = prepare_text(data["text"])
            else:
                raise ValueError("Выберите тип озвучки.")
            warnings = find_warnings(text, include_caps=False)
            if warnings:
                raise ValueError("\n".join(warnings))
            chunks = split_text(text, each_sentence=split)
            if snapshot != dictionary_snapshot(DICTIONARY_PATH):
                raise ValueError("Словари изменились во время обработки. Повторите озвучку.")
        except OSError:
            self.problem(500, "Не удалось прочитать словари.")
            return
        except ValueError as error:
            self.problem(400, str(error))
            return

        try:
            payload = synthesis_payload(text, speaker=speaker, speech_rate=rate)
            raw, ids = synthesize_chunks(self.server.tts_url, payload, chunks, pause_ms=pause)
            details = generation_metadata(data["text"], payload, chunks, ids, timecodes,
                                          snapshot, split, pause)
            details["text_mode"] = mode
            if scene is None:
                metadata = recording_metadata(raw, details)
                metadata["wav_path"] = "ozvuchka.wav"
            else:
                _, _, metadata = save_scene(raw, OUTPUT_DIR, scene, details)
        except (RuntimeError, OSError, ValueError) as error:
            if host in self.server.local_hosts:
                self.problem(502, f"Озвучка не получилась. {error}")
            else:
                self.log_error("TTS: %s", error)
                self.problem(502, "Озвучка не получилась. Попробуйте позже или сообщите администратору.")
            return
        if self.headers.get("Accept") == "multipart/form-data":
            self.respond(200, *result_parts(raw, metadata))
        else:
            self.respond(200, "audio/wav", raw)


class VoiceServer(ThreadingHTTPServer):
    def __init__(self, port, tts_url, internal_address=None):
        super().__init__(("127.0.0.1", port), VoiceHandler)
        self.tts_url = tts_url
        self.local_hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}
        self.allowed_origins = {host: f"http://{host}" for host in self.local_hosts}
        if internal_address is not None:
            origin, host = internal_address
            self.allowed_origins[host] = origin

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(15)
        return conn, address


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--base-url", default=configured_base_url())
    parser.add_argument("--internal-url", type=parse_origin,
                        help="Адрес страницы для коллег за корпоративным прокси")
    args = parser.parse_args()
    try:
        with VoiceServer(args.port, args.base_url, args.internal_url) as server:
            print(f"Озвучка открыта на http://127.0.0.1:{server.server_port}", flush=True)
            if args.internal_url:
                print(f"Адрес за внутренним прокси: {args.internal_url[0]}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except OSError as error:
        parser.exit(1, f"Не удалось запустить интерфейс: {error}\n")


if __name__ == "__main__":
    main()
