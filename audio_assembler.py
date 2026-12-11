"""Сборка PCM WAV с паузами между фрагментами."""
import io
import sys
import wave
from array import array


def read_pcm(raw):
    try:
        with wave.open(io.BytesIO(raw), "rb") as audio:
            params = (audio.getnchannels(), audio.getsampwidth(), audio.getframerate())
            count = audio.getnframes()
            frames = audio.readframes(count)
            if not count or len(frames) != count * params[0] * params[1]:
                raise ValueError("Сервер вернул пустой или неполный WAV.")
            return params, frames, count
    except (wave.Error, EOFError) as error:
        raise ValueError("Сервер вернул WAV в неподдерживаемом формате.") from error


def trim_leading_silence(raw):
    """Убрать тишину перед первым звуком в 16-битном WAV Vosk."""
    params, frames, _ = read_pcm(raw)
    channels, width, rate = params
    if width != 2:
        return raw

    samples = array("h", frames)
    if sys.byteorder == "big":
        samples.byteswap()
    # У Vosk в начале встречается тихий шум. Оставляем 5 мс перед звуком.
    first = next((index for index, value in enumerate(samples) if abs(value) > 64), None)
    if first is None:
        return raw
    start = max(0, first // channels - round(rate * 0.005))
    if not start:
        return raw

    output = io.BytesIO()
    with wave.open(output, "wb") as result:
        result.setnchannels(channels)
        result.setsampwidth(width)
        result.setframerate(rate)
        result.writeframes(frames[start * channels * width:])
    return output.getvalue()


def assemble_wavs(parts, pause_ms):
    parts = iter(parts)
    first = next(parts, None)
    if first is None:
        raise ValueError("Для сборки нужен хотя бы один WAV.")
    output = io.BytesIO()
    expected, first_frames, _ = read_pcm(first)
    channels, width, rate = expected
    silence_sample = b"\x80" if width == 1 else b"\x00" * width
    silence = silence_sample * channels * round(rate * pause_ms / 1000)
    with wave.open(output, "wb") as result:
        result.setnchannels(channels)
        result.setsampwidth(width)
        result.setframerate(rate)
        result.writeframesraw(first_frames)
        for index, part in enumerate(parts, start=2):
            params, frames, _ = read_pcm(part)
            if params != expected:
                raise ValueError(f"Фрагмент {index}: формат WAV отличается от первого фрагмента.")
            result.writeframesraw(silence)
            result.writeframesraw(frames)
    return output.getvalue()
