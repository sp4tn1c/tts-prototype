"""Подготовка записи обозначений и предупреждения перед синтезом."""
import re

from abbreviations import load_mapping



COUNTER = r'стойк(?:а|и|е|у|ам|ах|ами|ой|ою)|стоек'
GATE = r'выход(?:а|у|е|ом|ы|ов|ам|ами|ах)?'


def clean_input(text):
    text = re.sub(r'[^\S\n]+', ' ', text.replace('\r\n', '\n').replace('\r', '\n'))
    text = re.sub(r'№\s*', 'номер ', text)
    return text.strip()


def expand_airport_fields(text, number, genitive, unit, identifier_words):
    letters = load_mapping("label_letters.json")

    def interval(match):
        start, end = match['lo'], match['hi']
        if not 1 <= int(start) <= int(end) <= 999:
            raise ValueError(f"Некорректный диапазон: {match.group()}")
        prefix = match['field'] + 'с номерами '
        if start.startswith('0') or end.startswith('0'):
            return prefix + identifier_words(start) + ' — ' + identifier_words(end)
        return prefix + 'от ' + genitive(int(start)) + ' до ' + genitive(int(end))

    fields = rf'\b(?:{GATE}|{COUNTER}|терминал(?:а|у|е|ом)?)\s+'
    boundary = r'(?!\w|[.,:]\d|\s*[-‐‑–—]\s*[0-9])'
    interval_pattern = (
        rf'(?P<field>{fields})(?:номер\s+)?'
        r'(?:(?P<from>с)\s+)?(?P<lo>[0-9]{1,3})'
        r'(?(from)\s+по\s+|\s*[-‐‑–—]\s*)(?P<hi>[0-9]{1,3})'
    )
    text = re.sub(interval_pattern + boundary, interval, text, flags=re.I)

    # В словесном тексте не превращаем «выхода на посадку» в набор букв.
    # Чисто кириллические обозначения без цифр пишутся прописными.
    label = (r'(?-i:(?:[A-Za-zА-ЯЁа-яё]{1,4}[0-9]{1,4}|'
             r'(?=[A-Za-zА-ЯЁ]*[A-Za-z])[A-Za-zА-ЯЁ]{1,4}|'
             r'(?!(?:В|И|С|НА|ИЗ|ДО|ПО|К|ОТ|ДЛЯ)\s+[А-ЯЁа-яё])[А-ЯЁ]{1,3}))')
    item = rf'(?:{label}|[0-9]{{1,4}}){boundary}'
    separator = r'(?:\s*,\s*|\s+и\s+)'

    def item_words(part):
        token = part.group()
        prefix = token.rstrip('0123456789')
        digits = token[len(prefix):]
        if any(ch.upper() not in letters for ch in prefix):
            raise ValueError(f'Неизвестная буква в обозначении «{token}».')
        words = [letters[ch.upper()] for ch in prefix]
        if digits:
            words.append(identifier_words(digits))
        return ' '.join(words)

    def labels(match):
        return match[1] + re.sub(item, item_words, match[2], flags=re.I)

    text = re.sub(rf'({fields}(?:номер\s+)?)({item}(?:{separator}{item})*)',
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
    latin = re.findall(r'[\w+\u0301-]*[A-Za-z][\w+\u0301-]*', text)
    caps = re.findall(r'\b[А-ЯЁ]{2,}\b', text)
    if digits:
        warnings.append('Остались необработанные числа/обозначения: ' + ', '.join(dict.fromkeys(digits)))
    if latin:
        warnings.append('Осталась латиница: ' + ', '.join(dict.fromkeys(latin)))
    if include_caps and caps:
        warnings.append('Проверьте возможные сокращения или слова прописными буквами: ' + ', '.join(dict.fromkeys(caps)))
    return warnings
