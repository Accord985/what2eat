"""验证技法完成帧的选择、配图保存和无关内容跳过建档。"""

import tempfile
import unittest
import json
from unittest.mock import patch
from pathlib import Path

from scripts.ocr_probe import completion_frames
from scripts.recipe_probe import RECIPE, make_payload, save_photos, send, validate_draft


class PhotoTests(unittest.TestCase):
    def test_null_technique_links_are_empty_but_broken_links_fail(self):
        dish = dict(RECIPE, 菜名="牛肉滑蛋", 关联技法=None)
        draft = {"分类": "菜谱", "菜谱": [dish], "技法": [], "理由": "", "待确认": []}
        validate_draft(draft)
        self.assertEqual(dish["关联技法"], [])
        dish["关联技法"] = ["不存在的技法"]
        with self.assertRaises(ValueError):
            validate_draft(draft)

    def test_collection_does_not_use_another_segment_photo(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.jpg"
            path.write_bytes(b"example")
            payload = make_payload("", [("约 25.5 秒", path), ("第3页", path)])
            draft = {"菜谱": [{"时间段秒": [i*10, i*10+10], "成品图号": 1,
                             "步骤": [{"完成图号": 1}]} for i in range(8)],
                     "技法": [{"页码": [2], "完成图号": 1, "步骤": [{"完成图号": 2}]}]}
            save_photos(draft, payload, root)
            self.assertEqual([i for i, r in enumerate(draft["菜谱"]) if "成品图" in r], [2])
            self.assertEqual([i for i, r in enumerate(draft["菜谱"]) if "完成图" in r["步骤"][0]], [2])
            self.assertNotIn("完成图", draft["技法"][0]["步骤"][0])
            self.assertTrue((root / draft["技法"][0]["完成图"]).exists())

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
            self.assertEqual(recipe["成品图"], step["完成图"])
