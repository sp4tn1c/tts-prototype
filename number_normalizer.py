"""Количественные числительные в русских репликах."""
import re
import sys
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def tools():
    # Зависимости роликов не нужны для аэропортовых объявлений.
    local = Path(__file__).resolve().with_name(".video_deps")
    if local.is_dir() and str(local) not in sys.path:
        sys.path.append(str(local))
    try:
        import pymorphy3
        from num2words import num2words
    except ImportError as exc:
        raise ValueError("Для чисел в роликах выполните в папке проекта "
                         "python3 -m pip install --target .video_deps -r requirements.txt") from exc
    return pymorphy3.MorphAnalyzer(), num2words


DIGITS = re.compile(r"(?<![\w/+\-–—])(?<![0-9][.,:])(?:0|[1-9][0-9]{0,8})(?=\s+[а-яё])", re.I)
WORD = re.compile(r"\s+([а-яё]+(?:-[а-яё]+)*)", re.I)
GENITIVE = re.compile(r"\b(?:в течение|из|от|до|около|более|менее|без|после|для|свыше|порядка|вместо|среди|не хватает)\s*$", re.I)
GENDER = {"femn": "f", "masc": "m", "neut": "n"}


def quantity_case(before, noun, morph):
    if GENITIVE.search(before):
        return "g"
    last = re.search(r"\b([а-яё]+)\s*$", before, re.I)
    word = last[1].lower() if last else ""
    if word in ("к", "ко", "благодаря", "согласно"):
        return "d"
    if word in ("между", "над", "перед"):
        return "i"
    if word in ("с", "со"):
        return "i" if noun.tag.case == "ablt" else "g"
    if word in ("о", "об", "при"):
        return "p"
    if word in ("в", "на"):
        return "p" if noun.tag.case == "loct" else "a"
    if word in ("за", "через", "про"):
        return "a"
    cases = {p.tag.case for p in morph.parse(noun.word) if p.tag.POS == "NOUN"}
    if cases == {"datv"}:
        return "d"
    if cases == {"ablt"}:
        return "i"
    if not word:
        return "n"
    if noun.tag.case == "accs" and noun.tag.number == "sing":
        return "a"
    verb = morph.parse(word)[0]
    if verb.tag.POS in ("VERB", "INFN", "GRND") and "tran" in verb.tag:
        return "a"
    return "n"


def expand_video_quantities(text):
    """Число и ближайшее существительное с возможными определениями."""
    output = []
    cursor = 0
    for digits in DIGITS.finditer(text):
        morph, spell = tools()
        pos = digits.end()
        adjectives = []
        noun = None
        while True:
            token = WORD.match(text, pos)
            if not token:
                break
            parses = morph.parse(token[1])
            if parses[0].tag.POS in ("ADJF", "PRTF"):
                adjectives.append(parses[0])
                pos = token.end()
                continue
            noun = next((p for p in parses if p.tag.POS == "NOUN" and p.is_known), None)
            break
        if not noun:
            continue  # Остаточные цифры перехватит проверка перед отправкой.
        value = int(digits.group())
        case = quantity_case(text[:digits.start()], noun, morph)
        animate = case == "a" and noun.tag.animacy == "anim"
        gender = GENDER.get(noun.tag.gender, "m")
        spoken = spell(value, lang="ru", case=case, gender=gender, animate=animate)
        if 1000 <= value < 2000:
            spoken = re.sub(r"^одн(?:а|ой|у) ", "", spoken)
        output.extend((text[cursor:digits.start()], spoken))
        cursor = digits.end()
        # «Добавьте 3 новых пользователя» → «добавьте трёх новых пользователей».
        if animate and value % 10 in (2, 3, 4) and value % 100 not in (12, 13, 14):
            forms = [p.inflect({"plur", "gent"}) for p in adjectives + [noun]]
            if all(forms):
                output.append(" " + " ".join(p.word for p in forms))
                cursor = token.end()
    return "".join(output) + text[cursor:]
