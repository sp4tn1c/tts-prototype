"""Подстановка словарных ударений и подготовка разметки для Vosk."""
import json
import re
from pathlib import Path
from normalizers import normalize_text
from video_rules import expand_video_quantities, extract_dialogue


DICTIONARY_PATH = Path(__file__).with_name("dictionaries")
ACCENT = "\u0301"
VOWELS = "аеёиоуыэюяАЕЁИОУЫЭЮЯ"
# Дефисное слово считаем целиком, чтобы не менять часть названия.
WORD = re.compile(r"[А-Яа-яЁё+\u0301]+(?:[-‑][А-Яа-яЁё+\u0301]+)*")


def load_dictionary(path=DICTIONARY_PATH, *, phrases=False):
    """Прочитать словарь и проверить, что он меняет только ударения."""
    path = Path(path)
    if path.is_dir():
        result = {}
        # Явный список: черновики не подключаются случайно.
        # Формы и пользовательские исправления имеют приоритет.
        for name in ("city_forms.json",):
            result.update(load_dictionary(path / name))
        return result
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Словарь должен быть JSON-объектом: слово → слово с ударением.")
    result = {}
    for word, stressed in data.items():
        if not isinstance(word, str) or not isinstance(stressed, str):
            raise ValueError("Ключи и значения словаря должны быть строками.")
        parts = word.split(" ") if phrases else [word]
        if (not all(WORD.fullmatch(part) for part in parts) or "+" in word or ACCENT in word
                or stressed.replace(ACCENT, "").casefold() != word.casefold()):
            raise ValueError(f"Некорректная запись словаря: {word!r}")
        for index, char in enumerate(stressed):
            if char == ACCENT and (index == 0 or stressed[index - 1] not in VOWELS):
                raise ValueError(f"Ударение должно стоять после гласной: {word}")
        result[word.casefold()] = stressed
    return result


def copy_stress(original, stressed):
    letters = iter(original)
    return "".join(ACCENT if char == ACCENT else next(letters) for char in stressed)


def apply_phrase_stress(text, path):
    if not path.is_file():
        return text
    phrases = load_dictionary(path, phrases=True)
    if not phrases:
        return text
    alternatives = "|".join(re.escape(key) for key in sorted(phrases, key=len, reverse=True))
    # Уже размеченные слова не совпадают с ключами, в том числе на границах фразы.
    pattern = rf"(?<![\w+{ACCENT}])(?:{alternatives})(?![\w+{ACCENT}])"
    return re.sub(pattern, lambda match: copy_stress(
        match.group(), phrases[match.group().casefold()]
    ), text, flags=re.IGNORECASE)


def prepare_text(text, dictionary_path=DICTIONARY_PATH, *, video=False):
    """Сохранить ручные ударения, добавить словарные и перевести их в плюс."""
    text = normalize_text(text)
    if video:
        text = expand_video_quantities(text)
    dictionary = load_dictionary(dictionary_path)
    text = apply_phrase_stress(text, Path(dictionary_path) / "phrase_stress.json")

    def replace_word(match):
        original = match.group()
        # Ручная разметка пользователя важнее словаря.
        if "+" in original or ACCENT in original:
            return original
        stressed = dictionary.get(original.casefold())
        if stressed is None:
            return original
        # Переносим только знаки ударения, сохраняя исходный регистр букв.
        return copy_stress(original, stressed)

    marked = WORD.sub(replace_word, text)
    return re.sub(f"([{VOWELS}]){ACCENT}", r"+\1", marked)


def prepare_video_text(text):
    dialogue, timecodes = extract_dialogue(text)
    return prepare_text(dialogue, video=True), timecodes
