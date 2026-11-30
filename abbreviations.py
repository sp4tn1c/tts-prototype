"""Явно заданное произношение сокращений; неизвестные слова сохраняются."""
import json
import re
from pathlib import Path

PATH = Path(__file__).with_name('dictionaries') / 'abbreviations.json'


def load_abbreviations():
    data = json.loads(PATH.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or any(not isinstance(k, str) or not k or not isinstance(v, str) or not v.strip() for k, v in data.items()):
        raise ValueError('Словарь сокращений должен содержать непустые строки: сокращение → произношение.')
    return data


def expand_abbreviations(text, dictionary=None):
    dictionary = load_abbreviations() if dictionary is None else dictionary
    if not dictionary:
        return text
    # Регистр значим: сокращение не должно заменять часть обычного слова.
    pattern = '|'.join(re.escape(k) for k in sorted(dictionary, key=len, reverse=True))
    return re.sub(r'(?<!\w)(?:' + pattern + r')(?!\w)', lambda m: dictionary[m.group()], text)
