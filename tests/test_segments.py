import unittest

from text_processor import prepare_text, prepare_video_text
from text_segments import split_text


class SegmentTests(unittest.TestCase):
    def test_limit_example(self):
        sentence = "Выберите нужную заявку в списке."
        for count, lengths in [(30, [989]), (31, [989, 32]), (61, [989, 989, 32])]:
            text = " ".join([sentence] * count)
            chunks = split_text(text)
            self.assertEqual(list(map(len, chunks)), lengths)
            self.assertEqual(" ".join(chunks), text)
            self.assertEqual(split_text(text, each_sentence=True), [sentence] * count)

    def test_exact_limit(self):
        first = "а" * 996 + "."
        self.assertEqual(split_text(first + " Б."), [first + " Б."])
        self.assertEqual(split_text(first + " Бб."), [first, "Бб."])

    def test_keep_whole_sentences(self):
        self.assertEqual(split_text('Да! «Нет?»\nЕщё… Конец', limit=10),
                         ['Да! «Нет?»', 'Ещё… Конец'])
        self.assertEqual(split_text("Начало. Два слова.", limit=12), ["Начало.", "Два слова."])
        self.assertEqual(split_text("Да.\nДа. Нет.", limit=7), ["Да.\nДа.", "Нет."])

    def test_long_sentence(self):
        text = "Да. Один два три четыре. Он."
        self.assertEqual(split_text(text, limit=11), ["Да. Один", "два три", "четыре. Он."])
        self.assertEqual(split_text(text, limit=11, each_sentence=True),
                         ["Да.", "Один два", "три четыре.", "Он."])
        for bad in [" ", "Начало. " + "а" * 1001]:
            with self.assertRaises(ValueError):
                split_text(bad)

    def test_prepared_length(self):
        for source, prepare in [
            (" ".join(["Рейс SU1204 в Сочи."] * 35), prepare_text),
            (" ".join(["Создайте 21 заявку."] * 40), lambda s: prepare_video_text(s)[0]),
        ]:
            self.assertLess(len(source), 1000)
            prepared = prepare(source)
            self.assertGreater(len(prepared), 1000)
            chunks = split_text(prepared)
            self.assertEqual(len(chunks), 2)
            self.assertEqual(" ".join(chunks), prepared)
            self.assertTrue(all(len(c) <= 1000 and c.endswith(".") for c in chunks))
