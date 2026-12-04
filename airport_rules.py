"""Подготовка записи обозначений и предупреждения перед синтезом."""
import re

from abbreviations import load_mapping



COUNTER = r'стойк(?:а|и|е|у|ах|ами|ой)|стоек'
GATE = r'выход(?:а|у|е|ом|ы|ов|ах)?'


def clean_input(text):
    text = re.sub(r'[^\S\n]+', ' ', text.replace('\r\n', '\n').replace('\r', '\n'))
    text = re.sub(r'№\s*', 'номер ', text)
    return text.strip()


def expand_airport_fields(text, number, genitive, unit, identifier_words):
    letters = load_mapping("label_letters.json")

    def label(match):
        suffix = match['digits'] or ''
        spoken = letters[match['letter'].upper()] if match['letter'].upper() in letters else match['letter']
        if suffix:
            spoken += ' ' + identifier_words(suffix)
        return spoken

    def interval(match):
        start, end = match['lo'], match['hi']
        if not 1 <= int(start) <= int(end) <= 99:
            raise ValueError(f"Некорректный диапазон: {match.group()}")
        if start.startswith('0') or end.startswith('0'):
            return match[1].removesuffix('номер ') + 'с номерами ' + identifier_words(start) + ' — ' + identifier_words(end)
        prefix = match[1].removesuffix('номер ')
        return prefix + 'с номерами от ' + genitive(int(start)) + ' до ' + genitive(int(end))

    fields = rf'\b(?:{GATE}|{COUNTER}|терминал(?:а|у|е|ом)?)\s+(?:номер\s+)?'
    label_pattern = r'[A-Z][0-9]{0,4}'
    item = rf'(?:{label_pattern}|[0-9]{{1,4}})'
    boundary = r'(?!\w|[.,:]\d|\s*[-–—]\s*\w)'
    range_pattern = r'(?P<lo>[0-9]{1,2})\s*[-–—]\s*(?P<hi>[0-9]{1,2})'
    text = re.sub(rf'({fields}){range_pattern}{boundary}', interval, text, flags=re.I)

    def labels(match):
        def item_words(part):
            if part.group().isdigit():
                return identifier_words(part.group())
            return label(re.fullmatch(r'(?P<letter>[A-Z])(?P<digits>[0-9]*)', part.group(), re.I))
        return match[1] + re.sub(item, item_words, match[2], flags=re.I)

    text = re.sub(rf'({fields})({item}(?:\s*(?:,\s+|\bи\b\s+){item})*){boundary}',
                  labels, text, flags=re.I)
    def duration(match):
        n = int(match['n'])
        minute = match['kind'].lower().startswith('мин')
        forms = ('минута','минуты','минут') if minute else ('час','часа','часов')
        # После «на» одна минута → одну минуту.
        spoken = number(n, feminine=minute)
        if minute and n % 10 == 1 and n % 100 != 11:
            spoken = spoken[:-4] + 'одну'
            noun = 'минуту'
        else:
            noun = unit(n, forms)
        return spoken + ' ' + noun
    # Только длительность после «на», не даты, не время суток.
    def durations(match):
        result = match['prefix'] + re.sub(r'(?P<n>\d{1,3})\s*(?P<kind>мин\.?|ч\.?)(?!\w)', duration, match['items'], flags=re.I)
        tail = text[match.end():].lstrip()
        if match['items'].endswith('.') and (not tail or tail[0].isupper()):
            result += '.'
        return result
    text = re.sub(r'(?P<prefix>\bна\s+)(?P<items>\d{1,3}\s*(?:мин\.?|ч\.?)(?!\w)(?:\s+\d{1,3}\s*мин\.?(?!\w))?)', durations, text, flags=re.I)
    return text


def expand_airport_codes(text):
    codes = load_mapping("airport_codes.json")
    if not codes:
        return text
    choices = '|'.join(re.escape(code) for code in codes)
    return re.sub(
        r'(\bаэропорт(?:а|у|е|ом|ы|ов|ах)?\s+)(?P<code>' + choices + r')(?!\w)',
        lambda m: m[1] + codes[m['code'].upper()],
        text,
        flags=re.I,
    )


def find_warnings(text, include_caps=True):
    warnings = []
    digits = re.findall(r'\b\w*\d\w*(?:[:.,-]\w+)*', text)
    latin = re.findall(r'\b[A-Za-z][A-Za-z0-9-]*\b', text)
    caps = re.findall(r'\b[А-ЯЁ]{2,}\b', text)
    if digits:
        warnings.append('Остались необработанные числа/обозначения: ' + ', '.join(dict.fromkeys(digits)))
    if latin:
        warnings.append('Осталась латиница: ' + ', '.join(dict.fromkeys(latin)))
    if include_caps and caps:
        warnings.append('Проверьте возможные сокращения или слова прописными буквами: ' + ', '.join(dict.fromkeys(caps)))
    return warnings
