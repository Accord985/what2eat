"""验证字幕不变时跳过识别、换字时重读，以及自动排除重复播放的片段。"""

import unittest
from importlib.util import find_spec


@unittest.skipUnless(find_spec("cv2") and find_spec("numpy"), "需要本地 OCR 环境")
class SubtitleFrameTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from scripts.subtitle_frames import CaptionGate, LoopDetector
        self.np = np
        self.gate = CaptionGate()
        self.loop = LoopDetector()

    def test_ignore_background_and_refresh_position(self):
        frame = self.np.zeros((80, 100, 3), dtype="uint8")
        frame[50:55, 15:65:2] = 255
        self.gate.update(0, frame, [(10, 45, 70, 60)])
        frame[:40] = 220
        self.assertFalse(self.gate.changed(.5, frame))
        self.assertTrue(self.gate.changed(2, frame))
        frame[50:55, 15:65:2] = 0
        self.assertTrue(self.gate.changed(1, frame))

    def test_recover_short_caption_only_from_empty_frame(self):
        from pathlib import Path
        from unittest.mock import Mock, patch
        from scripts.ocr_probe import recover_empty
        from scripts.subtitle_frames import boxes_for
        hit = [[[0, 0], [10, 0], [10, 10], [0, 10]], "盐", .996]
        self.assertTrue(boxes_for([hit], 40, 40))
        engine = Mock(return_value=([hit], None))
        records = [{"file": "a.jpg", "lines": [{"text": "腌制"}]},
                   {"file": "b.jpg", "lines": []}]
        with patch("cv2.imread", return_value=self.np.zeros((40, 40, 3), dtype="uint8")):
            recover_empty(records, Path("."), engine)
        engine.assert_called_once()
        self.assertEqual(records[1]["lines"][0]["text"], "盐")
        self.assertTrue(records[1]["lines"][0]["recovered"])

    def test_loop_requires_sequence(self):
        for i in range(36):
            image = self.np.full((24, 16, 3), (i % 24) * 10, dtype="uint8")
            cut = self.loop.observe(i * .5, image)
            if i < 35:
                self.assertIsNone(cut)
        self.assertEqual(cut, 12)

    def test_static_recipe_card_is_not_a_loop(self):
        image = self.np.full((24, 16, 3), 175, dtype="uint8")
        for i in range(80):
            self.assertIsNone(self.loop.observe(i, image))
