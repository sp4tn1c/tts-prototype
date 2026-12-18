"""Проверка CLI без подключения к корпоративному серверу."""
import io
import json
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import tts_client
from scene_output import dictionary_snapshot


class SceneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.sent = []

    def request(self, base, path, payload=None):
        if path == "/api/jobs":
            self.sent.append(payload)
            jid = str(len(self.sent))
            return json.dumps({"id": jid, "status": "succeeded",
                               "audio_url": f"/api/jobs/{jid}/audio/original.wav"}).encode()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 1000, 0, "NONE", ""))
            w.writeframes(bytes([200, 0]) * 500)
        return buf.getvalue()

    def render(self, rate, *options):
        args = ["tts_client.py", "synthesize", "--model-id", tts_client.DEFAULT_MODEL,
                "--video", "--scene", "501", "--speech-rate", str(rate),
                "--text", "[00:05] Откройте карточку заявки. Проверьте данные.", *options]
        with patch("sys.argv", args), patch.object(tts_client, "OUTPUT_DIR", self.directory), \
                patch.object(tts_client, "request", self.request), redirect_stdout(io.StringIO()):
            tts_client.main()

    def test_two_versions(self):
        self.render(1.0, "--split", "--pause-ms", "300")
        first = {p: p.read_bytes() for p in self.directory.iterdir()}
        self.render(1.1, "--split", "--pause-ms", "300")
        for path, data in first.items():
            self.assertEqual(path.read_bytes(), data)
        for i, rate in enumerate([1.0, 1.1]):
            path = self.directory / f"scene_501_v00{i + 1}.json"
            meta = json.loads(path.read_text())
            self.assertEqual(meta["speech_rate"], rate)
            self.assertEqual(meta["voice"], "female_0")
            self.assertEqual(meta["model_version"], "0.9")
            self.assertEqual(meta["duration_seconds"], 1.3)
            self.assertEqual(meta["pause_count"], 1)
            self.assertEqual(meta["pause_ms"], 300)
            self.assertEqual(meta["timecodes"], ["00:05"])
            self.assertEqual(meta["original_text"], "[00:05] " + meta["prepared_text"])
            self.assertIsNotNone(datetime.fromisoformat(meta["generated_at"]).tzinfo)
            self.assertTrue(path.with_suffix(".wav").exists())
            self.assertEqual(meta["job_ids"], [str(2*i+1), str(2*i+2)])
            for jid, text in zip(meta["job_ids"], meta["fragments"]):
                self.assertEqual(dict(meta["generation_settings"], text=text), self.sent[int(jid)-1])
            self.assertEqual(meta["dictionary_version"],
                             dictionary_snapshot(tts_client.DICTIONARY_PATH)["dictionary_version"])

    def test_no_join(self):
        self.render(1.05, "--speaker", "3", "--pause-ms", "600")
        meta = json.loads((self.directory / "scene_501_v001.json").read_text())
        self.assertEqual(meta["voice"], "male_0")
        self.assertEqual(meta["requested_pause_ms"], 600)
        self.assertEqual((meta["pause_count"], meta["pause_ms"]), (0, 0))

    def test_dictionary_changes(self):
        path = self.directory / "city_forms.json"
        path.write_text("{}")
        old = dictionary_snapshot(self.directory)
        path.write_text('{"Тула": "Ту́ла"}')
        self.assertNotEqual(old["dictionary_version"],
                            dictionary_snapshot(self.directory)["dictionary_version"])
