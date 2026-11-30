"""Правила для числовых полей аэропортовых объявлений. Без зависимостей."""
import re
from airport_rules import clean_input, expand_airport_fields
from abbreviations import expand_abbreviations, load_abbreviations

ONES = 'ноль один два три четыре пять шесть семь восемь девять'.split()
TEENS = 'десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split()
TENS = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят', 'шестьдесят', 'семьдесят', 'восемьдесят', 'девяносто']
HUNDREDS = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот', 'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']
GEN_ONES = 'нуля одного двух трёх четырёх пяти шести семи восьми девяти'.split()
GEN_TEENS = 'десяти одиннадцати двенадцати тринадцати четырнадцати пятнадцати шестнадцати семнадцати восемнадцати девятнадцати'.split()


def unit(n, forms):
    return forms[2] if 11 <= n % 100 <= 14 else forms[0] if n % 10 == 1 else forms[1] if 2 <= n % 10 <= 4 else forms[2]


def number(n, feminine=False):
    if not 0 <= n <= 9999:
        raise ValueError('Поддерживаются номера от 0 до 9999.')
    if n == 0:
        return 'ноль'
    parts = []
    if n >= 1000:
        thousands, n = divmod(n, 1000)
        parts += [number(thousands, feminine=True), unit(thousands, ('тысяча', 'тысячи', 'тысяч'))]
    if n >= 100:
        parts.append(HUNDREDS[n // 100]); n %= 100
    if n >= 20:
        parts.append(TENS[n // 10]); n %= 10
    if n >= 10:
        parts.append(TEENS[n - 10])
    elif n:
        parts.append(('одна' if n == 1 else 'две') if feminine and n in (1, 2) else ONES[n])
    return ' '.join(parts)


def genitive(n):
    """Родительный падеж для часов и минут (0–59)."""
    if n < 10:
        return GEN_ONES[n]
    if n < 20:
        return GEN_TEENS[n - 10]
    tens = {20: 'двадцати', 30: 'тридцати', 40: 'сорока', 50: 'пятидесяти', 60: 'шестидесяти', 70: 'семидесяти', 80: 'восьмидесяти', 90: 'девяноста'}
    return tens[n // 10 * 10] + (' ' + GEN_ONES[n % 10] if n % 10 else '')


def normalize_text(text):
    text = clean_input(text)
    text = expand_airport_fields(text, number, genitive, unit)
    # Точку не считаем разделителем времени: 13.55 может быть другим числом.
    def time_words(match):
        prep = match['prep'] or ''
        hour, minute = int(match['hour']), int(match['minute'])
        if hour > 23 or minute > 59:
            raise ValueError(f'Некорректное время: {hour:02}:{minute:02}')
        gen = prep.strip().lower() in ('до', 'после', 'с', 'со')
        h = genitive(hour) if gen else number(hour)
        hu = ('часа' if hour % 10 == 1 and hour != 11 else 'часов') if gen else unit(hour, ('час', 'часа', 'часов'))
        result = f'{prep}{h} {hu}'
        if minute:
            m = genitive(minute) if gen else number(minute, feminine=True)
            if gen and minute % 10 == 1 and minute != 11:
                m = m.rsplit('одного', 1)[0] + 'одной'
            mu = ('минуты' if minute % 10 == 1 and minute != 11 else 'минут') if gen else unit(minute, ('минута', 'минуты', 'минут'))
            result += f' {m} {mu}'
        return result
    text = re.sub(r'(?<![\w:.,])(?P<prep>\b(?:в|до|после|со|с)\s+)?(?P<hour>\d{1,2}):(?P<minute>\d{2})(?![\w:.,]\d|[\w:])', time_words, text, flags=re.I)
    abbreviations = load_abbreviations()
    text = expand_abbreviations(text, abbreviations)
    codes = [value for key, value in abbreviations.items() if re.fullmatch(r'[A-Z0-9]{2}', key)]
    code_pattern = '|'.join(re.escape(value) for value in sorted(codes, key=len, reverse=True))
    optional_code = '(?:(?:' + code_pattern + r')\s+)?' if codes else ''
    def identifier(match):
        digits = match['digits']
        if len(digits) == 4 and match['prefix'].lower().startswith('рейс'):
            # В каждой паре сохраняем ведущий ноль: 1204 → двенадцать ноль четыре.
            def pair(value):
                return ' '.join(ONES[int(d)] for d in value) if value.startswith('0') else number(int(value))
            spoken = pair(digits[:2]) + ' ' + pair(digits[2:])
        else:
            spoken = ' '.join(ONES[int(d)] for d in digits) if digits.startswith('0') else number(int(digits))
        return match['prefix'] + spoken
    # Список должен состоять только из чисел, запятых и союза «и».
    def list_words(match):
        return match['prefix'] + re.sub(r'\d+', lambda m: number(int(m.group())), match['items'])
    text = re.sub(r'(?P<prefix>\b(?:стойк(?:а|и|е|у|ах|ами|ой)|выход(?:а|у|е|ом)?)\s+(?:номер\s+)?)(?P<items>\d{1,4}(?:\s*(?:,|и)\s*\d{1,4})+)(?![\w:.,]\d|\w)', list_words, text, flags=re.I)
    text = re.sub(r'(?P<prefix>\bрейс(?:а|у|ом|е|ы|ов)?\s+(?:(?:номер|№)\s*)?' + optional_code + r'|(?:выход(?:а|у|е|ом)?|стойк(?:а|и|е|у|ах|ами|ой))\s+(?:(?:номер|№)\s*)?)(?P<digits>\d{1,4})(?!\w|[.,:]\d|\s*[-–]\s*\d)', identifier, text, flags=re.I)
    return text
