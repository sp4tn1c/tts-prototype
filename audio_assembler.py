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


# Для PCM16 Vosk: фон у границ обычно ниже 32 из 32768.
QUIET_LEVEL = 32


def _speech_bounds(frames, channels):
    """Индексы первого и следующего за последним активных кадров во всех каналах."""
    samples = array("h", frames)
    if sys.byteorder == "big":
        samples.byteswap()
    first = next((i for i, x in enumerate(samples) if abs(x) > QUIET_LEVEL), None)
    if first is None:
        # Нельзя уверенно отделить очень тихую речь от фона.
        return 0, len(samples) // channels
    tail = next(i for i, x in enumerate(reversed(samples)) if abs(x) > QUIET_LEVEL)
    return first // channels, (len(samples) - tail - 1) // channels + 1


def trim_leading_silence(raw):
    """Обрезать только начало одиночной записи Vosk."""
    return assemble_wavs([raw], 0)


def assemble_wavs(parts, pause_ms, *, trim_edges=True):
    """Для PCM16 Vosk включить сохранённые края обоих WAV в паузу."""
    if pause_ms < 0:
        raise ValueError("Пауза не может быть отрицательной.")
    output = io.BytesIO()
    expected = None
    previous_tail = 0
    for index, part in enumerate(parts, start=1):
        params, frames, count = read_pcm(part)
        if expected is None:
            expected = params
            channels, width, rate = params
            stride = channels * width
            gap = round(rate * pause_ms / 1000)
            quiet_frame = (b"\x80" if width == 1 else b"\x00" * width) * channels
            # Оставляем до 20 мс с каждой стороны стыка для тихих согласных.
            guard = min(round(rate * 0.020), gap // 2)
        elif params != expected:
            raise ValueError(f"Фрагмент {index}: формат WAV отличается от первого фрагмента.")

        first, end = (0, count)
        if trim_edges and width == 2:
            first, end = _speech_bounds(frames, channels)
        if index == 1:
            start = max(0, first - round(rate * 0.005))
        else:
            head = min(first, guard)
            start = first - head
            # Предыдущий хвост и текущее начало уже занимают часть паузы.
            output.write(quiet_frame * (gap - previous_tail - head))

        previous_tail = min(count - end, guard)
        output.write(frames[start * stride:(end + previous_tail) * stride])
        # Последний WAV сохраняет естественное затухание целиком.
        final_tail = frames[(end + previous_tail) * stride:]

    if expected is None:
        raise ValueError("Для сборки нужен хотя бы один WAV.")
    output.write(final_tail)
    wav = io.BytesIO()
    with wave.open(wav, "wb") as result:
        result.setnchannels(channels)
        result.setsampwidth(width)
        result.setframerate(rate)
        result.writeframes(output.getbuffer())
    return wav.getvalue()
