"""验证网页字幕、总结的读取、失败回退及批量检查的隔离。"""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.batch_probe import run
from scripts.video_context import VideoContext, inspect_video


class VideoContextTest(unittest.TestCase):
    def test_failure_keeps_ocr(self):
        video = Mock()
        video.evaluate.side_effect = RuntimeError("private")
        info = inspect_video(video)
        self.assertTrue(info.failed)
        self.assertEqual(info.combine("原稿"), "原稿")
        self.assertNotIn("private", info.report())

    def test_budget_preserves_ocr_and_complete_cues(self):
        info = VideoContext(1, ("1s 盐", "2s " + "姜" * 100), "仅作提示")
        original = "字" * 15960
        result = info.combine(original)
        self.assertTrue(result.startswith(original))
        self.assertIn("1s 盐", result)
        self.assertNotIn("姜", result)
        self.assertLessEqual(len(result), 16000)
        self.assertIn("仅作提示", VideoContext(summary="仅作提示").combine(""))

    def test_probe_only_skips_processing_even_if_cached(self):
        with tempfile.TemporaryDirectory() as folder, patch("scripts.batch_probe.process") as process:
            root = Path(folder)
            (root / "case-ig-61").mkdir()
            fetch = Mock(return_value="检查完成")
            link = "https://www.instagram.com/reel/a/"
            self.assertEqual(run([link, link], root, {}, fetch, probe_only=True), 0)
            fetch.assert_called_once()
            process.assert_not_called()

    @unittest.skipUnless(os.getenv("TEST_CHROME"), "设置 TEST_CHROME=1 运行本地播放器测试")
    def test_chrome(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_content("""<article><video></video>
                <div class="comments"><div class="ai-summary">AI总结：评论区的错误答案</div></div>
                <button class="ai-summary">AI总结：点击生成视频总结</button>
                <div hidden class="ai-summary">AI总结：隐藏的错误内容</div></article>""")
            video = page.query_selector("video")
            self.assertEqual(inspect_video(video), VideoContext())
            video.evaluate("""v => {
                const t = v.addTextTrack('captions', '中文', 'zh');
                t.addCue(new VTTCue(1.25, 3, '<b>加盐</b>'));
                t.addCue(new VTTCue(1.25, 3, '加盐'));
                t.mode = 'disabled';
                v.parentElement.insertAdjacentHTML('beforeend',
                    '<section class="ai-summary">AI 总结：先加盐再用小火慢炖</section>');
            }""")
            self.assertEqual(inspect_video(video), VideoContext(1, ("1.25s 加盐",), "先加盐再用小火慢炖"))
            self.assertEqual(video.evaluate("v => v.textTracks[0].mode"), "disabled")
            browser.close()
