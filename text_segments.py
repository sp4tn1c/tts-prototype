"""Разбиение подготовленного текста для запросов к TTS."""
import re

TEXT_LIMIT = 1000
SENTENCE_BOUNDARY = re.compile(r"""[.!?…]+[»”"'’)]*(?=\s|$)""")


WORD = re.compile(r"\S+")


def _sentence_spans(text):
    """Границы предложений без окружающих пробелов."""
    start = 0
    for end in SENTENCE_BOUNDARY.finditer(text):
        yield start, end.end()
        start = end.end()
        while start < len(text) and text[start].isspace():
            start += 1
    if start < len(text):
        yield start, len(text)


def split_text(text, *, each_sentence=False, limit=TEXT_LIMIT):
    """Заполнить запросы целыми предложениями, разрезая только слишком длинные."""
    if limit < 1:
        raise ValueError("Лимит TTS должен быть положительным.")
    text = text.strip()
    if not text:
        raise ValueError("Введите текст для озвучки.")
    if not each_sentence and len(text) <= limit:
        return [text]

    chunks = []
    start = None
    end = 0
    for left, right in _sentence_spans(text):
        # Сохраняем исходные пробелы и переводы строк внутри запроса.
        if right - left <= limit:
            spans = [(left, right)]
        else:
            spans = (word.span() for word in WORD.finditer(text, left, right))
        for a, b in spans:
            if b - a > limit:
                raise ValueError("Фрагмент без пробелов превышает лимит TTS.")
            if start is not None and b - start > limit:
                chunks.append(text[start:end])
                start = None
            if start is None:
                start = a
            end = b
        if each_sentence:
            chunks.append(text[start:end])
            start = None
    if start is not None:
        chunks.append(text[start:end])
    return chunks
