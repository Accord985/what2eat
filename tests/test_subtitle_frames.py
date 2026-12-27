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
        self.assertTrue(self.gate.changed(4, frame))
        frame[50:55, 15:65:2] = 0
        self.assertTrue(self.gate.changed(1, frame))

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
