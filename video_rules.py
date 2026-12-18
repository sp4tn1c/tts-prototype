"""Разметка реплик для роликов."""
import re


ANNOTATION = re.compile(r"\[([^\[\]\n]*)\]")
TIMECODE = re.compile(r"(?:[0-9]{2}:[0-5][0-9]|[0-9]{2}):[0-5][0-9]")
# После таких слов скобки обычно содержат надпись интерфейса.
UI_CONTEXT = re.compile(
    r"\b(?:кнопк[аеиу]|раздел[ае]?|вкладк[ауеи]|значени[ея]|статус[ае]?|"
    r"пункт[ае]?|меню|пол[ея]|окн[оеа]|ссылк[ауе]|параметр[ае]?|"
    r"нажмите|выберите|откройте|введите|укажите|перейдите в|на|или|и)\s*$", re.I
)


def extract_dialogue(text):
    """Вернуть реплику и таймкоды в порядке появления."""
    timecodes = []

    def replace(match):
        content = match[1].strip()
        if TIMECODE.fullmatch(content):
            timecodes.append(content)
            return " "
        tag, colon, body = content.partition(":")
        if colon and body.strip():
            if tag.strip().lower() == "монтаж":
                return " "
            if tag.strip().lower() == "текст":
                return f"«{body.strip()}»"
        if (content and not colon and not re.fullmatch(r"монтаж|пауза|музыка|смена кадра", content, re.I)
                and UI_CONTEXT.search(text, 0, match.start())):
            return f"«{content}»"
        raise ValueError(f"Неясная пометка {match.group()}. Для озвучки используйте "
                         "«кавычки» или [текст: ...], для комментария — [монтаж: ...].")

    dialogue = ANNOTATION.sub(replace, text).strip()
    if "[" in dialogue or "]" in dialogue:
        raise ValueError("Проверьте квадратные скобки в сценарии.")
    dialogue = re.sub(r"[ \t]+([.,!?…:;])", r"\1", dialogue)
    dialogue = re.sub(r"[ \t]+", " ", dialogue)
    if not dialogue:
        raise ValueError("В сценарии нет текста для озвучки.")
    return dialogue, timecodes
