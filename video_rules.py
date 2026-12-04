"""Извлечение реплик и чтение количеств в сценариях роликов."""
import re

from normalizers import genitive, number, unit


ANNOTATION = re.compile(r"\[([^\[\]\n]*)\]")
TIMECODE = re.compile(r"(?:[0-9]{2,}:)?[0-9]{2}:[0-5][0-9]")
QUANTITY = re.compile(
    r"(?<![\w/+-])(?<![0-9][.,:])"
    r"(?P<prep>(?:из|от|до|около|более|менее|без|после)\s+)?"
    r"(?P<digits>0|[1-9][0-9]{0,3})\s+"
    r"(?P<noun>заяв(?:ка|ки|ок)|заказ(?:а|ов)?|товар(?:а|ов)?|"
    r"позици(?:я|и|й)|пользовател(?:ь|я|ей))\b",
    re.IGNORECASE,
)
GEN_HUNDREDS = (
    "", "ста", "двухсот", "трёхсот", "четырёхсот", "пятисот",
    "шестисот", "семисот", "восьмисот", "девятисот",
)


def extract_dialogue(text):
    """Вернуть реплику и таймкоды в порядке появления."""
    timecodes = []

    def remove_annotation(match):
        annotation = match[1].strip()
        if TIMECODE.fullmatch(annotation):
            timecodes.append(annotation)
        return " "

    dialogue = ANNOTATION.sub(remove_annotation, text).strip()
    if "[" in dialogue or "]" in dialogue:
        raise ValueError("Проверьте квадратные скобки в сценарии.")
    if not dialogue:
        raise ValueError("В сценарии нет текста для озвучки.")
    return dialogue, timecodes


def quantity_genitive(value, feminine):
    if not value:
        return genitive(value)
    thousands, remainder = divmod(value, 1000)
    hundreds, rest = divmod(remainder, 100)
    parts = []
    if thousands == 1:
        parts.append("тысячи")
    elif thousands:
        parts.extend((genitive(thousands), "тысяч"))
    if hundreds:
        parts.append(GEN_HUNDREDS[hundreds])
    if rest:
        tail = genitive(rest)
        if feminine and unit(rest, (True, False, False)):
            tail = tail.removesuffix("одного") + "одной"
        parts.append(tail)
    return " ".join(parts)


def expand_video_quantities(text):
    def replace(match):
        noun = match["noun"]
        feminine = noun.lower().startswith(("заяв", "позици"))
        value = int(match["digits"])
        if match["prep"]:
            return f"{match['prep']}{quantity_genitive(value, feminine)} {noun}"
        spoken = number(value, feminine=feminine)
        if spoken.startswith("одна тысяча"):
            spoken = spoken.removeprefix("одна ")
        return f"{spoken} {noun}"

    return QUANTITY.sub(replace, text)
