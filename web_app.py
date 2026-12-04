"""Локальная страница синтеза речи."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from airport_rules import find_warnings
from audio_assembler import read_pcm
from text_processor import prepare_text, prepare_video_text
from text_segments import split_text
from tts_client import configured_base_url, synthesis_payload, synthesize_chunks


PAGE = Path(__file__).with_name("web_interface.html")
MAX_REQUEST_BYTES = 65536


class VoiceHandler(BaseHTTPRequestHandler):
    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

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
        if not self.allowed_host():
            self.problem(403, "Откройте интерфейс по локальному адресу.")
        elif self.path != "/":
            self.problem(404, "Страница не найдена.")
        else:
            self.respond(200, "text/html; charset=utf-8", PAGE.read_bytes())

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("Origin") not in (
            None, f"http://{self.headers.get('Host')}",
        ):
            self.problem(403, "Запрос разрешён только с локальной страницы.")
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
            self.problem(502, f"Озвучка не получилась. {error}")
            return
        self.respond(200, "audio/wav", raw)


class VoiceServer(ThreadingHTTPServer):
    def __init__(self, port, tts_url):
        super().__init__(("127.0.0.1", port), VoiceHandler)
        self.tts_url = tts_url

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(15)
        return conn, address


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--base-url", default=configured_base_url())
    args = parser.parse_args()
    try:
        with VoiceServer(args.port, args.base_url) as server:
            print(f"Озвучка открыта на http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except OSError as error:
        parser.exit(1, f"Не удалось запустить интерфейс: {error}\n")


if __name__ == "__main__":
    main()
