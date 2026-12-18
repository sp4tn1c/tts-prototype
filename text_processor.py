"""Подстановка словарных ударений и подготовка разметки для Vosk."""
import json
import re
from pathlib import Path
from abbreviations import load_mapping
from normalizers import normalize_text
from number_normalizer import expand_video_quantities
from video_rules import extract_dialogue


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


def repair_mixed_names(text, dictionary, *, marked_only=False):
    """Заменять похожие буквы только в известных словоформах городов."""
    pairs = load_mapping("letter_lookalikes.json")
    for latin, russian in pairs.items():
        if not re.fullmatch('[A-ZË]', latin) or not re.fullmatch('[А-ЯЁ]', russian):
            raise ValueError(f"Проверьте соответствие букв {latin!r} → {russian!r}")
    table = str.maketrans({**pairs, **{k.lower(): v.lower() for k, v in pairs.items()}})

    def repair(match):
        word = match.group()
        if marked_only and "+" not in word and ACCENT not in word:
            return word
        if not re.search('[А-Яа-яЁё]', word) or not re.search('[A-Za-zËë]', word):
            return word
        fixed = word.translate(table)
        key = fixed.replace('+', '').replace(ACCENT, '').casefold()
        if key in dictionary:
            return fixed
        raise ValueError(f"Смешаны кириллица и латиница в слове «{word}». "
                         "Исправьте написание перед озвучкой.")

    return STRESS_TOKEN.sub(repair, text)


STRESS_TOKEN = re.compile(r"[\w+\u0301]+(?:[-‑][\w+\u0301]+)*")


def validate_stress(text):
    """Проверить синтаксис разметки, сохраняя выбор ударного слога оператором."""
    if "+" not in text and ACCENT not in text:
        return
    for match in STRESS_TOKEN.finditer(text):
        word = match.group()
        if "+" not in word and ACCENT not in word:
            continue
        for part in re.split("[-‑]", word):
            if part.count("+") + part.count(ACCENT) > 1:
                raise ValueError(f"Ошибка ударения в «{word}». Оставьте одно ударение "
                                 "в каждой части слова и используйте только один способ разметки.")
            if "+" in part:
                pos = part.index("+") + 1
                if pos == len(part) or part[pos] not in VOWELS:
                    raise ValueError(f"Ошибка ударения в «{word}». Поставьте «+» "
                                     "непосредственно перед гласной, например «Т+ула».")
            if ACCENT in part:
                pos = part.index(ACCENT)
                if pos == 0 or part[pos - 1] not in VOWELS:
                    raise ValueError(f"Ошибка ударения в «{word}». Поставьте знак U+0301 "
                                     "сразу после гласной, например «Ту́ла».")


def prepare_text(text, dictionary_path=DICTIONARY_PATH, *, video=False):
    """Сохранить ручные ударения, добавить словарные и перевести их в плюс."""
    # Проверяем до преобразования кодов и чисел, чтобы показать исходное слово.
    dictionary = load_dictionary(dictionary_path)
    if "+" in text or ACCENT in text:
        # В размеченном названии ударная гласная тоже может быть латинской.
        text = repair_mixed_names(text, dictionary, marked_only=True)
        validate_stress(text)
    text = normalize_text(text)
    if video:
        text = expand_video_quantities(text)
    text = repair_mixed_names(text, dictionary)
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
    validate_stress(marked)
    return re.sub(f"([{VOWELS}]){ACCENT}", r"+\1", marked)


def prepare_video_text(text):
    dialogue, timecodes = extract_dialogue(text)
    return prepare_text(dialogue, video=True), timecodes
