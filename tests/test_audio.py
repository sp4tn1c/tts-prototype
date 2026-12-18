"""Проверки стыков PCM без обращения к серверу."""
import io
import struct
import unittest
import wave
from unittest.mock import patch

from audio_assembler import assemble_wavs, read_pcm
from tts_client import DEFAULT_MODEL, synthesize_chunks


def wav(values, rate=1000, channels=1, width=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((channels, width, rate, 0, "NONE", ""))
        w.writeframes(struct.pack(f"<{len(values)}{'h' if width == 2 else 'B'}", *values))
    return buf.getvalue()


def samples(raw):
    _, data, _ = read_pcm(raw)
    return [v for v, in struct.iter_unpack("<h", data)]


class AudioTests(unittest.TestCase):
    def test_gap_including_model_padding(self):
        for rate in (1000, 22050):
            for ms in (0, 1, 15, 300, 800):
                with self.subTest(rate=rate, ms=ms):
                    padding = [0] * round(rate * 0.605)
                    part = wav(padding + [-80, 900, 45] + padding, rate)
                    audio = assemble_wavs([part] * 3, ms)
                    expected = [-80, 900, 45]
                    gap = [0] * round(rate * ms / 1000)
                    self.assertEqual(samples(audio), [0] * round(rate * .005) +
                                     expected + gap + expected + gap + expected + padding)

    def test_quiet_sounds_and_internal_break(self):
        middle = [900] + [0] * 420 + [-700]
        left = wav(middle + [18] * 12 + [0] * 600)
        right = wav([0] * 600 + [-20] * 11 + [1500])
        self.assertEqual(samples(assemble_wavs([left, right], 300)),
                         middle + [18] * 12 + [0] * 277 + [-20] * 11 + [1500])

    def test_stereo_and_short_edges(self):
        first = wav([0, 250, 0, 0], channels=2)
        last = wav([0, 0, -180, 0], channels=2)
        self.assertEqual(samples(assemble_wavs([first, last], 5)),
                         [0, 250] + [0, 0] * 5 + [-180, 0])

    def test_formats(self):
        with self.assertRaises(ValueError):
            assemble_wavs([], 0)
        with self.assertRaises(ValueError):
            assemble_wavs([wav([100]), wav([100], rate=8000)], 300)
        part = wav([130], width=1)
        self.assertEqual(read_pcm(assemble_wavs([part, part], 2))[1], bytes([130, 128, 128, 130]))

    @patch("tts_client.synthesize_part")
    def test_client(self, synth):
        synth.side_effect = [('a', wav([0] * 600 + [500] + [0] * 550)),
                             ('b', wav([0] * 605 + [-900]))]
        audio, ids = synthesize_chunks("local", {"model_id": DEFAULT_MODEL}, ["Раз.", "Два."])
        self.assertEqual(ids, ["a", "b"])
        self.assertEqual(samples(audio), [0] * 5 + [500] + [0] * 300 + [-900])
