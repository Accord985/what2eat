"""验证字幕去重、不同用量的保留，以及可疑数字和无字幕画面的关键帧选择。"""

import unittest

from scripts.ocr_probe import keyframes, subtitles


def frame(t, text):
    return {"time": t, "lines": [{"text": text, "confidence": .99}]}


class OCRTest(unittest.TestCase):
    def test_merge_neighbours_keep_later_occurrences(self):
        text = subtitles([frame(0, "Add sugar"), frame(.5, "Add sugar"),
                          frame(4, "Add sugar"), frame(5, "300")])
        self.assertEqual(text.count("Add sugar"), 2)
        self.assertIn("0.00–0.50s", text)
        self.assertNotIn("300", text)

    def test_different_amounts_are_not_merged(self):
        for a, b in [("静置8到12小时", "静置1到2小时"), ("加入半勺生抽", "加入一勺生抽"),
                     ("搅拌加入0.5g食盐", "搅拌加入5g食盐")]:
            text = subtitles([frame(0, a), frame(.5, b)])
            self.assertIn(a, text)
            self.assertIn(b, text)

    def test_review_uncertain_digit_even_with_high_confidence(self):
        rows = [frame(t, "冷藏日到12小时" if t == 2 else "食材") for t in range(10)]
        self.assertIn("数字待核", subtitles(rows))
        self.assertEqual([r["time"] for r in keyframes(rows, 3)], [0, 2, 9])

    def test_without_subtitles(self):
        rows = [{"time": t, "lines": []} for t in range(6)]
        self.assertEqual(subtitles(rows), "")
        self.assertEqual(len(keyframes(rows, 4)), 4)

    def test_repeated_digit_error_leaves_room_for_later_review(self):
        rows = [frame(t, "冷藏日到12小时" if t in (2, 3, 4) else "原料") for t in range(15)]
        rows[9] = frame(9, "静置2口到3口分钟")
        self.assertIn(rows[9], keyframes(rows, 6))
