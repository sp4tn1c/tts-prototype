"""Страница синтеза речи для локального запуска или внутреннего прокси."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from airport_rules import find_warnings
from audio_assembler import read_pcm
from text_processor import prepare_text, prepare_video_text
from text_segments import split_text
from tts_client import configured_base_url, synthesis_payload, synthesize_chunks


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
            mode = data.get("mode", "airport")
            if mode == "video":
                text, _ = prepare_video_text(data["text"])
            elif mode == "airport":
                text = prepare_text(data["text"])
            else:
                raise ValueError("Выберите тип озвучки.")
            warnings = find_warnings(text, include_caps=False)
            if warnings:
                raise ValueError("\n".join(warnings))
            chunks = split_text(text)
        except ValueError as error:
            self.problem(400, str(error))
            return

        try:
            raw, _ = synthesize_chunks(self.server.tts_url, synthesis_payload(text), chunks)
            read_pcm(raw)
        except (RuntimeError, OSError, ValueError) as error:
            if host in self.server.local_hosts:
                self.problem(502, f"Озвучка не получилась. {error}")
            else:
                self.log_error("TTS: %s", error)
                self.problem(502, "Озвучка не получилась. Попробуйте позже или сообщите администратору.")
            return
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
