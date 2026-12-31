"""离线验证批量去重、素材隔离、盲测输入和已计费结果复用。"""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.batch_probe import blind_inputs, process, resolve_link, run
from scripts.recipe_probe import read_shots


class BatchTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def fixture(self, pages=True):
        folder = self.root / "selected"
        folder.mkdir()
        rows = []
        for i, text in enumerate(["封面", "十道家常牛肉", "切块", "小火焖"], 1):
            t = i if pages else i * 2
            f = f"page-{i:03d}.jpg" if pages else f"shot-{i:02d}-{t:.3f}.jpg"
            (folder / f).write_bytes(str(i).encode())
            rows.append(json.dumps({"time": t, "lines": [{"text": text, "confidence": .99}]}))
        (self.root / "ocr-raw.jsonl").write_text("\n".join(rows), encoding="utf8")
        (self.root / "subtitles.txt").write_text("正文泄露答案", encoding="utf8")
        return read_shots(folder)

    def test_post_without_caption_or_cover(self):
        self.fixture()
        with patch("scripts.batch_probe.send", return_value={"分类":"菜谱","菜谱":[],"技法":[]}) as mock:
            process(self.root, True, blind=True)
        blocks = mock.call_args.args[0]["messages"][1]["content"]
        self.assertEqual(blocks[0]["text"], "第3页\n切块\n第4页\n小火焖")
        self.assertEqual(len(blocks), 5)

    def test_audio_supplements_video_but_cannot_leak_into_blind_test(self):
        self.fixture(False)
        (self.root / "asr.txt").write_text("[00:00] 十道菜的口播", encoding="utf8")
        with patch("scripts.batch_probe.send", return_value={"分类":"菜谱","菜谱":[],"技法":[]}) as mock:
            process(self.root, True)
            process(self.root, True, blind=True)
        normal, blind = [c.args[0]["messages"][1]["content"][0]["text"] for c in mock.call_args_list]
        self.assertIn("正文泄露答案", normal)
        self.assertIn("十道菜的口播", normal)
        self.assertNotIn("口播", blind)

    def test_video_without_intro_or_count(self):
        text, images = blind_inputs(self.root, self.fixture(False))
        self.assertNotIn("十道", text)
        self.assertNotIn("封面", text)
        self.assertIn("切块", text)
        self.assertEqual(len(images), 2)

    def test_opening_montage_before_first_dish_is_not_sent(self):
        images = self.fixture(False)
        raw = self.root / "ocr-raw.jsonl"
        rows = [json.loads(line) for line in raw.read_text(encoding="utf8").splitlines()]
        rows[1]["lines"][0]["text"] = "合集预告"
        rows[2]["lines"][0]["text"] = "第一道"
        raw.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
        content, selected = blind_inputs(self.root, images)
        self.assertEqual(selected, images[-1:])
        self.assertNotIn("预告", content)
        self.assertNotIn("第一道", content)

    def test_preview_does_not_create_a_sample_directory(self):
        from scripts.recipe_probe import main
        self.fixture()
        with patch("scripts.recipe_probe.ROOT", self.root), patch("sys.argv", [
                "recipe_probe.py", "--shots", str(self.root / "selected")]):
            main()
        self.assertEqual(list((self.root / ".recipe-test").iterdir()), [])

    def test_duplicate_and_failed_item_do_not_stop_later_items(self):
        fetch = Mock(side_effect=[ValueError("无法播放"), None])
        with patch("scripts.batch_probe.process", return_value="待提交") as check:
            failed = run(["https://www.instagram.com/reel/abc/",
                          "https://www.instagram.com/reels/abc/",
                          "https://www.instagram.com/reel/ABC/"], self.root, {}, fetch)
        self.assertEqual((failed, fetch.call_count, check.call_count), (1, 2, 1))

    def test_restore_exported_link(self):
        code = "a" * 24
        url = "https://www.xiaohongshu.com/explore/" + code
        full = url + "?xsec_token=test"
        self.assertEqual(resolve_link(url, {code: full}), ("xhs-" + code, full))

    def test_no_repeat_billing(self):
        (self.root / "usage.json").write_text("{}")
        with patch("scripts.batch_probe.send") as send:
            self.assertIn("计费", process(self.root, True))
            (self.root / "skipped.json").write_text('{"分类":"无关"}', encoding="utf8")
            self.assertEqual(process(self.root, True), "已有无关")
            send.assert_not_called()
