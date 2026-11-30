"""Подготовка записи обозначений и предупреждения перед синтезом."""
import re

LETTERS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', ['а','бэ','цэ','дэ','е','эф','гэ','аш','и','джей','ка','эль','эм','эн','о','пэ','ку','эр','эс','тэ','у','вэ','дубль вэ','икс','игрек','зет']))


def clean_input(text):
    text = re.sub(r'[^\S\n]+', ' ', text.replace('\r\n', '\n').replace('\r', '\n'))
    text = re.sub(r'№\s*', 'номер ', text)
    # Разделяем слитный код только в контексте рейса.
    text = re.sub(r'(\bрейс(?:а|у|ом|е|ы|ов)?\s+(?:номер\s+)?)([A-Z]{2}|[A-Z][0-9])\s*(\d{1,4})(?!\w)', r'\1\2 \3', text, flags=re.I)
    return text.strip()


def expand_airport_fields(text, number, genitive, unit):
    def label(match):
        suffix = match['digits'] or ''
        spoken = LETTERS[match['letter'].upper()]
        if suffix:
            spoken += ' ' + number(int(suffix))
        return match['prefix'] + spoken
    text = re.sub(r'(?P<prefix>\b(?:выход(?:а|у|е|ом)?|терминал(?:а|у|е|ом)?)\s+(?:номер\s+)?)(?P<letter>[A-Z])(?P<digits>\d{1,3})?(?![\w-])', label, text, flags=re.I)
    def interval(match):
        lo, hi = int(match['lo']), int(match['hi'])
        if not 1 <= lo <= hi <= 99:
            raise ValueError('Диапазон стоек/выходов должен идти по возрастанию от 1 до 99.')
        return match['prefix'] + 'с номерами от ' + genitive(lo) + ' до ' + genitive(hi)
    text = re.sub(r'(?P<prefix>\b(?:стойки|стойках|выходы|выходах)\s+)(?P<lo>\d{1,2})\s*[-–—]\s*(?P<hi>\d{1,2})(?![\w.,:]\d|\w)', interval, text, flags=re.I)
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


def find_warnings(text):
    warnings = []
    digits = re.findall(r'\b\w*\d\w*(?:[:.,-]\w+)*', text)
    latin = re.findall(r'\b[A-Za-z][A-Za-z0-9-]*\b', text)
    caps = re.findall(r'\b[А-ЯЁ]{2,}\b', text)
    if digits:
        warnings.append('Остались необработанные числа/обозначения: ' + ', '.join(dict.fromkeys(digits)))
    if latin:
        warnings.append('Осталась латиница: ' + ', '.join(dict.fromkeys(latin)))
    if caps:
        warnings.append('Проверьте возможные сокращения или слова прописными буквами: ' + ', '.join(dict.fromkeys(caps)))
    return warnings
