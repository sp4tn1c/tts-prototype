"""Разбиение подготовленного текста для запросов к TTS."""
import re

TEXT_LIMIT = 1000
SENTENCE_BOUNDARY = re.compile(r"""[.!?…]+[»”"'’)]*(?=\s|$)""")


def split_text(text, *, each_sentence=False, limit=TEXT_LIMIT):
    if not text.strip():
        raise ValueError("Введите текст для озвучки.")
    if not each_sentence and len(text) <= limit:
        return [text]

    sentences = []
    start = 0
    for end in SENTENCE_BOUNDARY.finditer(text):
        sentences.append(text[start:end.end()].strip())
        start = end.end()
    if text[start:].strip():
        sentences.append(text[start:].strip())

    chunks = []
    for sentence in sentences:
        if len(sentence) <= limit:
            chunks.append(sentence)
            continue

        pending = ""
        for word in sentence.split():
            if len(word) > limit:
                raise ValueError("Фрагмент без пробелов превышает лимит TTS.")
            if pending and len(pending) + 1 + len(word) > limit:
                chunks.append(pending)
                pending = ""
            pending = f"{pending} {word}" if pending else word
        chunks.append(pending)
    return chunks
