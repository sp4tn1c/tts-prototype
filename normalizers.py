"""Правила для числовых полей аэропортовых объявлений. Без зависимостей."""
import re
from airport_rules import clean_input, expand_airport_codes, expand_airport_fields
from abbreviations import expand_abbreviations, load_abbreviations, load_mapping

ONES = 'ноль один два три четыре пять шесть семь восемь девять'.split()
TEENS = 'десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split()
TENS = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят', 'шестьдесят', 'семьдесят', 'восемьдесят', 'девяносто']
HUNDREDS = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот', 'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']
GEN_HUNDREDS = (
    "", "ста", "двухсот", "трёхсот", "четырёхсот", "пятисот",
    "шестисот", "семисот", "восьмисот", "девятисот",
)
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
    """Родительный падеж для времени и диапазонов номеров."""
    if not 0 <= n <= 999:
        raise ValueError("Ожидается число от 0 до 999.")
    if n >= 100:
        hundreds, rest = divmod(n, 100)
        return GEN_HUNDREDS[hundreds] + (' ' + genitive(rest) if rest else '')
    if n < 10:
        return GEN_ONES[n]
    if n < 20:
        return GEN_TEENS[n - 10]
    tens = {20: 'двадцати', 30: 'тридцати', 40: 'сорока', 50: 'пятидесяти', 60: 'шестидесяти', 70: 'семидесяти', 80: 'восьмидесяти', 90: 'девяноста'}
    return tens[n // 10 * 10] + (' ' + GEN_ONES[n % 10] if n % 10 else '')


DAT_ONES = 'нулю одному двум трём четырём пяти шести семи восьми девяти'.split()


def dative(n, feminine=False):
    if n < 10:
        return 'одной' if n == 1 and feminine else DAT_ONES[n]
    if n < 20:
        return GEN_TEENS[n - 10]
    tens, ones = divmod(n, 10)
    return genitive(tens * 10) + (' ' + dative(ones, feminine) if ones else '')


def identifier_words(digits):
    if digits.startswith('0'):
        return ' '.join(ONES[int(digit)] for digit in digits)
    return number(int(digits))


def normalize_text(text):
    text = clean_input(text)
    text = expand_airport_fields(text, number, genitive, unit, identifier_words)
    # Точку не считаем разделителем времени: 13.55 может быть другим числом.
    def time_words(match):
        prep = match['prep'] or ''
        hour, minute = int(match['hour']), int(match['minute'])
        if hour > 23 or minute > 59:
            raise ValueError(f'Некорректное время: {hour:02}:{minute:02}')
        gen = prep.strip().lower() in ('до', 'после', 'с', 'со')
        if prep.strip().lower() in ('к', 'ко'):
            h_unit = 'часу' if unit(hour, ('час', 'часа', 'часов')) == 'час' else 'часам'
            result = f'{prep}{dative(hour)} {h_unit}'
            if minute:
                m_unit = 'минуте' if unit(minute, ('минута', 'минуты', 'минут')) == 'минута' else 'минутам'
                result += f' {dative(minute, feminine=True)} {m_unit}'
            return result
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
    text = re.sub(r'(?<![\w:.,])(?P<prep>\b(?:в|до|после|со|с|ко|к)\s+)?(?P<hour>\d{1,2}):(?P<minute>\d{2})(?![\w:.,]\d|[\w:])', time_words, text, flags=re.I)
    text = expand_airport_codes(text)
    text = expand_abbreviations(text, load_abbreviations())
    airline_codes = load_mapping("airline_codes.json")
    known_codes = '|'.join(re.escape(key) for key in sorted(airline_codes, key=len, reverse=True))
    flight_digits = r'(?P<digits>[0-9]{1,4})(?!\w|[.,:]\d|\s*[-‐‑–—]\s*\d|[-‐‑][A-Za-z])'

    def identifier(match):
        digits = match['digits']
        if len(digits) == 4:
            spoken = identifier_words(digits[:2]) + ' ' + identifier_words(digits[2:])
        else:
            spoken = identifier_words(digits)
        code = match.groupdict().get('code')
        return airline_codes[code.upper()] + ' ' + spoken if code else match['prefix'] + spoken

    # Известный код сам указывает на рейс. Для голых цифр нужен контекст.
    if known_codes:
        coded = rf'\b(?P<code>{known_codes})\s*(?:[-‐‑–]\s*)?'
        text = re.sub(coded + flight_digits, identifier, text, flags=re.I)
    prefix = r'(?P<prefix>\bрейс(?:а|у|ом|е|ы|ов)?\s+(?:номер\s*)?)'
    return re.sub(prefix + flight_digits, identifier, text, flags=re.I)
