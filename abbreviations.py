"""Явно заданное произношение сокращений; неизвестные слова сохраняются."""
import json
import re
from pathlib import Path

DICTIONARIES = Path(__file__).with_name('dictionaries')


def load_mapping(filename):
    data = json.loads((DICTIONARIES / filename).read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or any(not isinstance(k, str) or not k or not isinstance(v, str) or not v.strip() for k, v in data.items()):
        raise ValueError(f'{filename}: ожидается словарь непустых строк.')
    return data


def load_abbreviations():
    return load_mapping("abbreviations.json")


def expand_abbreviations(text, dictionary=None):
    dictionary = load_abbreviations() if dictionary is None else dictionary
    if not dictionary:
        return text
    # Регистр значим: сокращение не должно заменять часть обычного слова.
    pattern = '|'.join(re.escape(k) for k in sorted(dictionary, key=len, reverse=True))
    return re.sub(r'(?<!\w)(?:' + pattern + r')(?!\w)', lambda m: dictionary[m.group()], text)
