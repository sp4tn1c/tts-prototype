"""Проверки объявлений без подключения к TTS."""
import unittest

from abbreviations import load_mapping
from airport_rules import find_warnings
from text_processor import prepare_text, repair_mixed_names


class AirportTests(unittest.TestCase):
    def check(self, source, expected):
        with self.subTest(source=source):
            result = prepare_text(source)
            self.assertEqual(result, expected)
            self.assertEqual(find_warnings(result, include_caps=False), [])

    def test_alphabets(self):
        letters = load_mapping("label_letters.json")
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
        self.assertEqual(set(letters), set(alphabet))
        for letter in alphabet:
            for char in (letter, letter.lower()):
                self.check(f"Выход {char}05.", f"Выход {letters[letter]} ноль пять.")

    def test_mixed_case(self):
        for latin, russian in zip("ABCEËHKMOPTXY", "АВСЕЁНКМОРТХУ"):
            for char, replacement in [(latin, russian), (latin.lower(), russian.lower())]:
                with self.subTest(char=char):
                    name = "а" + replacement
                    self.assertEqual(repair_mixed_names("а" + char, {name.casefold(): name}), name)
        self.check("mинсk, tомсk, Мосkвa, Яkytск.", "м+инск, т+омск, Москв+а, Як+утск.")
        self.check("Рейс SU-1204 в Cочи. Выход АB.",
                   "Рейс эс у двенадцать ноль четыре в С+очи. Выход а бэ.")

    def test_city(self):
        self.check('Ваш рейс отправляется в Cочи.', 'Ваш рейс отправляется в С+очи.')
        self.check('Москвa, Cоч+и, Со́чи.', 'Москв+а, Соч+и, С+очи.')
        for name in ['Zочи', 'Соqи', 'Сочi', 'Тecт']:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                prepare_text('Рейс в ' + name)
        self.assertTrue(find_warnings('Соqи', include_caps=False))

    def test_gates(self):
        for label in ('АB', 'AB', 'АБ', 'ab'):
            self.check('Пройдите к выходу ' + label + '.', 'Пройдите к выходу а бэ.')
        self.check('Выходы АB05, A5 и B00.', 'Выходы а бэ ноль пять, а пять и бэ ноль ноль.')
        self.check('У выхода на посадку.', 'У выхода на посадку.')
        self.check('Выход В.', 'Выход вэ.')
        self.assertTrue(find_warnings(prepare_text('Выход AB05X.'), include_caps=False))

    def test_flight(self):
        for sep in ('', ' ', '-', '–', '‑', ' - '):
            self.check('SU' + sep + '1204', 'эс у двенадцать ноль четыре')
            self.check('Рейс SU' + sep + '1204 вылетает из Пулково.',
                       'Рейс эс у двенадцать ноль четыре вылетает из Пулково.')
        self.check('Рейс №SU-0004.', 'Рейс номер эс у ноль ноль ноль четыре.')
        self.check('Рейс S7-005.', 'Рейс эс сэвэн ноль ноль пять.')
        for punctuation in [',', '.', ':', ')', ' (посадка)', ' — Москва.', '—Москва.']:
            self.check('Рейс SU1204' + punctuation,
                       'Рейс эс у двенадцать ноль четыре' + punctuation.replace('Москва', 'Москв+а'))

    def test_dative_plural(self):
        self.check('Просим обратиться к стойкам 201 и 202.',
                   'Просим обратиться к стойкам двести один и двести два.')
        self.check('Пройдите к выходам A05 и B02.',
                   'Пройдите к выходам а ноль пять и бэ ноль два.')

    def test_counters(self):
        for sep in ['-', '–', '—', ' — ', '‑', ' –', '- ']:
            for prefix in ('', '№ ', '№'):
                self.check('Регистрация у стоек ' + prefix + '101' + sep + '105.',
                           'Регистрация у стоек с номерами от ста одного до ста пяти.')
        self.check('Стойки 101–115.', 'Стойки с номерами от ста одного до ста пятнадцати.')
        self.check('Стойки 99–105.', 'Стойки с номерами от девяноста девяти до ста пяти.')
        self.check('Стойки 201 и 202.', 'Стойки двести один и двести два.')
        self.check('Регистрация у стоек с 105 по 112.',
                   'Регистрация у стоек с номерами от ста пяти до ста двенадцати.')
        self.check('Стойки 200–999.', 'Стойки с номерами от двухсот до девятисот девяноста девяти.')
        self.check('Регистрация у стоек 5 и 6.', 'Регистрация у стоек пять и шесть.')
        with self.assertRaisesRegex(ValueError, '105–101'):
            prepare_text('Стойки 105–101.')
