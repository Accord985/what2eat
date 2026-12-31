"""验证精简版只显示烹饪信息，保留关键参数并保护手动编辑。"""

from pathlib import Path
import tempfile
import unittest

from scripts.recipe_card import render_card, write_card


class RecipeCardTest(unittest.TestCase):
    def test_hide_evidence_keep_amount_and_timing(self):
        dish = {"菜名": "示例", "食材": [{"名称": "盐", "用量": "2g", "依据": "字幕"}],
                "步骤": [{"操作": "小火焖 10 分钟，不翻动", "依据": "字幕",
                        "完成图": "photos/step-01.jpg"}]}
        dish["厨具"] = ["炒锅", "剪刀", "炒锅"]
        card = render_card({"菜谱": [dish], "待确认": ["识别备注"]})
        self.assertIn("**厨具**　炒锅、剪刀\n\n**步骤**\n\n1. 小火焖", card)
        for value in ["盐 2g", "小火焖 10 分钟，不翻动", "photos/step-01.jpg", "1 项待确认"]:
            self.assertIn(value, card)
        self.assertNotIn("字幕", card)
        self.assertIn("识别备注", card)

    def test_collection_and_manual_edits(self):
        draft = {"菜谱": [{"菜名": f"菜{i}", "步骤": ["切片"]} for i in range(8)],
                 "技法": [{"名称": "刀工", "步骤": ["切丝"]}]}
        self.assertEqual(render_card(draft).count("<details>"), 9)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_card(folder, {"分类": "待确认"})
            self.assertFalse((folder / "recipe.md").exists())
            write_card(folder, draft)
            (folder / "recipe.md").write_text("手动修订", encoding="utf-8")
            write_card(folder, draft)
            self.assertEqual((folder / "recipe.md").read_text(encoding="utf-8"), "手动修订")
