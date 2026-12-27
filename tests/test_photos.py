"""验证技法完成帧的选择、配图保存和无关内容跳过建档。"""

import tempfile
import unittest
import json
from unittest.mock import patch
from pathlib import Path

from scripts.ocr_probe import completion_frames
from scripts.recipe_probe import make_payload, save_photos, send


class PhotoTests(unittest.TestCase):
    @patch("scripts.recipe_probe.wait_for_off_peak")
    @patch("scripts.recipe_probe.api_key", return_value="test")
    @patch("scripts.recipe_probe.urllib.request.build_opener")
    def test_unrelated_is_skipped_but_uncertain_is_kept(self, opener, *_):
        response = opener.return_value.open.return_value.__enter__.return_value
        for category in ("无关", "待确认"):
            draft = {"分类": category, "理由": "测试", "菜谱": [], "技法": [], "待确认": []}
            response.read.return_value = json.dumps({"choices": [{
                "finish_reason": "stop", "message": {"content": json.dumps(draft)}
            }]}).encode()
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder)
                send(make_payload("测试", []), out)
                self.assertEqual((out / "draft.json").exists(), category == "待确认")
                self.assertEqual((out / "skipped.json").exists(), category == "无关")
                self.assertFalse((out / "photos").exists())

    def test_end_before_next_action(self):
        rows = [{"time": t, "lines": [{"text": s}] if s else []}
                for t, s in enumerate(["煮至浓稠，加入米饭", "", "翻炒均匀", "", "撒芝士"])]
        self.assertEqual(completion_frames(rows, 3), [rows[0], rows[3]])

    def test_use_visible_result_before_cutaway(self):
        rows = [{"time": 1, "lines": [{"text": "食材可以在锅中滑动"}]},
                {"time": 2, "lines": []}]
        self.assertEqual(completion_frames(rows, 1), rows[:1])

    def test_only_supplied_images_are_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "source.jpg"
            path.write_bytes(b"example")
            payload = make_payload("", [("1s", path)])
            recipe = {"成品图号": 1, "步骤": [{"完成图号": 2, "完成图": "../bad"}]}
            step = {"完成图号": 1}
            save_photos({"菜谱": [recipe], "技法": [{"步骤": [step]}]}, payload, root)
            for photo in [recipe["成品图"], step["完成图"]]:
                self.assertEqual((root / photo).read_bytes(), b"example")
            self.assertEqual(recipe["步骤"], [{}])
            self.assertEqual(step["完成图来源"], "图1，1s")
