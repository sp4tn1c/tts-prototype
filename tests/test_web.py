"""Интеграционные проверки оболочки на localhost без TTS."""
import io
import json
import tempfile
import threading
import unittest
import wave
from email.parser import BytesParser
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import web_app


def render(base, payload, chunks, *, pause_ms):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as audio:
        audio.setparams((1, 2, 22050, 0, 'NONE', ''))
        audio.writeframes(b'\x00\x00' * 22050)
    return buf.getvalue(), [str(i) for i in range(len(chunks))]


class WebTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        for obj, attr, value in [(web_app, "OUTPUT_DIR", self.directory),
                                 (web_app.VoiceHandler, "log_message", lambda *args: None)]:
            mock = patch.object(obj, attr, value)
            mock.start()
            self.addCleanup(mock.stop)
        mock = patch.object(web_app, 'synthesize_chunks', side_effect=render)
        self.synth = mock.start()
        self.addCleanup(mock.stop)
        self.server = web_app.VoiceServer(0, "http://unused")
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()

    def post(self, data, accept='multipart/form-data', status=200):
        client = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            client.request('POST', '/api/synthesize', json.dumps(data).encode(),
                           {'Content-Type': 'application/json', 'Accept': accept})
            response = client.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status)
            if status != 200 or accept != 'multipart/form-data':
                return raw
            header = 'Content-Type: ' + response.getheader('Content-Type') + '\r\n\r\n'
            parts = BytesParser().parsebytes(header.encode() + raw).get_payload()
            return json.loads(parts[0].get_payload(decode=True)), parts[1].get_payload(decode=True)
        finally:
            client.close()

    def test_versions(self):
        for version, rate in enumerate([1, 1.1], 1):
            meta, audio = self.post(dict(mode='video', scene=501, split=True, pause_ms=500,
                                         speaker='3', speech_rate=rate, text='[00:05] Раз. Два.'))
            self.assertEqual(meta['version'], version)
            self.assertEqual(meta['speech_rate'], rate)
            self.assertEqual(meta['voice'], 'male_0')
            self.assertEqual(meta['pause_ms'], 500)
            self.assertEqual(meta['fragments'], ['Раз.', 'Два.'])
            self.assertEqual(self.synth.call_args.kwargs['pause_ms'], 500)
            wav = self.directory / meta['wav_path']
            self.assertEqual(wav.read_bytes(), audio)
            self.assertEqual(json.loads(wav.with_suffix('.json').read_text()), meta)
        self.assertEqual(len(list(self.directory.iterdir())), 4)

    def test_default_and_legacy(self):
        data = dict(text='Рейс SU1204.')
        meta, audio = self.post(data)
        self.assertEqual(meta['voice'], 'female_0')
        self.assertEqual(meta['pause_count'], 0)
        self.assertEqual(self.post(data, 'audio/wav'), audio)
        self.assertFalse(list(self.directory.iterdir()))

    def test_stress_before_synthesis(self):
        for mode, word in [('airport', 'Ту+ла'), ('video', 'Ту́ла́')]:
            raw = self.post(dict(mode=mode, text='Город ' + word + '.'), status=400)
            self.assertIn(word, json.loads(raw)['error'])
        self.synth.assert_not_called()
        self.assertFalse(list(self.directory.iterdir()))

    def test_invalid_options(self):
        for options in [dict(scene=2), dict(speaker='9'), dict(speech_rate=1.13),
                        dict(pause_ms=-1), dict(split='true'), dict(mode='video', scene=0)]:
            self.post(dict(text='Раз.', **options), status=400)
        self.synth.assert_not_called()
