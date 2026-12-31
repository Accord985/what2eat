"""验证字幕去重、不同用量的保留，以及可疑数字和无字幕画面的关键帧选择。"""

import unittest

from scripts.ocr_probe import caption_loop, keyframes, subtitles


def frame(t, text):
    return {"time": t, "lines": [{"text": text, "confidence": .99}]}


class OCRTest(unittest.TestCase):
    def test_noise_filter_preserves_digits_units_and_raw_records(self):
        rows = [frame(i, text) for i, text in enumerate(
            ["先煎蛋", "等它凝固", "FOTILE", "翻面", "30秒", "转小火", "油温", "emis", "ml"])]
        rows[0]["lines"].extend([
            {"text": "903C不粘法", "original": "9030不粘法", "confidence": .97},
            {"text": "9030不粘法", "confidence": .90}])
        text = subtitles(rows)
        for noise in ("FOTILE", "emis", "903C"):
            self.assertNotIn(noise, text)
        for valid in ("30秒", "ml", "9030不粘法", "翻面"):
            self.assertIn(valid, text)
        self.assertEqual(rows[2]["lines"][0]["text"], "FOTILE")
        self.assertIn("FOTILE", subtitles([frame(0, "FOTILE")]))

    def test_loop_with_an_ocr_error_in_the_middle(self):
        opening = ["还有人铁锅一用就粘吗", "告诉你们一个方法", "903C不粘法", "这个是我提出来的啊"]
        rows = [frame(i, s) for i, s in enumerate(opening)]
        rows += [frame(i+150, s.replace("903C", "9030")) for i, s in enumerate(opening)]
        self.assertEqual(caption_loop(rows), 150)

    def test_loop_requires_three_ordered_captions(self):
        phrases = ["番茄肥牛芝士饭", "准备一颗洋葱", "加入半勺蚝油"]
        rows = [frame(i*2, s) for i, s in enumerate(phrases)]
        replay = [frame(41+i*2.3, s) for i, s in enumerate(phrases)]
        self.assertIsNone(caption_loop(rows + replay[:2]))
        self.assertEqual(caption_loop(rows + replay), 41)

    def test_disagreeing_reread_preserves_original(self):
        row = frame(1, "冷藏8到12小时")
        row["lines"][0]["original"] = "冷藏日到12小时"
        text = subtitles([row])
        self.assertIn("数字待核", text)
        self.assertIn("8到12", text)
        self.assertIn("日到12", text)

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
