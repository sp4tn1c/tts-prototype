import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import tts_client
from text_processor import prepare_text, prepare_video_text


class StressTests(unittest.TestCase):
    def assert_rejected(self, word):
        with self.subTest(word=word), self.assertRaises(ValueError) as error:
            prepare_text(f"Проверка слова «{word}».")
        self.assertIn(f"«{word}»", str(error.exception))

    def test_bad_plus(self):
        for word in ("к+ран", "Ту+ла", "го+род", "+вылет", "город+", "+", "Т++ула"):
            self.assert_rejected(word)

    def test_bad_unicode(self):
        for word in ("\u0301Тула", "Т\u0301ула", "Тул\u0301а", "кран\u0301", "\u0301"):
            self.assert_rejected(word)

    def test_duplicate(self):
        for word in ("т+ул+а", "Ту́ла́", "Т+ула́", "Ту́л+а", "Т+у́ла", "Ту́́ла"):
            self.assert_rejected(word)

    def test_manual_priority(self):
        for source in ("Тул+а", "Тула́"):
            self.assertEqual(prepare_text(source), "Тул+а")
        self.assertEqual(prepare_text("Время начал+а посадки."), "Время начал+а посадки.")
        self.assertEqual(prepare_text("+Ачинск, Ту́ла, из Череповца́."), "+Ачинск, Т+ула, из Череповц+а.")
        self.assertEqual(prepare_text("С+oчи"), "С+очи")
        self.assertEqual(prepare_text("С+анкт-Петербу́рг"), "С+анкт-Петерб+ург")

    def test_video(self):
        self.assertEqual(prepare_video_text("[монтаж: +вылет] Го́род.")[0], "Г+ород.")
        with self.assertRaisesRegex(ValueError, "Ту.ла"):
            prepare_video_text("[00:05] Город Ту+ла.")

    def test_no_submission(self):
        for cmd in ("submit", "synthesize"):
            args = ["tts_client.py", cmd, "--model-id", tts_client.DEFAULT_MODEL,
                    "--text", "Первое предложение. Ту+ла."]
            with patch("sys.argv", args), patch.object(tts_client, "request") as request, redirect_stdout(io.StringIO()):
                with self.assertRaises(ValueError):
                    tts_client.main()
                request.assert_not_called()
