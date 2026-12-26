"""验证小红书链接补全、缺失令牌过滤，以及 Instagram 收藏分组和去重。"""

import unittest

from scripts.extract_links import import_links, instagram_posts, instagram_text, note_url


class InstagramTest(unittest.TestCase):
    def test_merge_groups_and_preserve_caption(self):
        url = "https://www.instagram.com/reel/Ab_1-/"
        post = [{"label": "URL", "href": url + "?ref=sharing"}]
        caption = "番茄炒蛋 🍅"
        media = {"title": "Media", "dict": [{"dict": [
            {"label": "URL", "href": "https://instagram.com/p/Ab_1-/"},
            {"label": "Caption", "value": caption.encode().decode("latin-1")}] }]}
        entries, skipped = instagram_posts([{"label_values": post}], [
            {"label_values": [media, {"label": "Name", "value": "Recipe "}]},
            {"label_values": [{"label": "Name", "value": "Lunch"}, media]}])
        self.assertEqual(skipped, 0)
        self.assertEqual(entries, [{"url": url, "caption": caption, "groups": {"Recipe", "Lunch"}}])
        self.assertEqual(instagram_text(caption), caption)

    def test_ignore_invalid_urls_and_keep_case(self):
        posts = [{"label_values": [{"label": "URL", "value": url}]} for url in
                 ["https://instagram.com/p/a", "https://instagram.com/p/A",
                  "https://instagram.com/profile/", "https://instagram.com.example.org/p/abc/"]]
        entries, skipped = instagram_posts(posts + [{}], [])
        self.assertEqual((len(entries), skipped), (2, 3))


class NoteURLTest(unittest.TestCase):
    def setUp(self):
        self.note_id = "a" * 24
        self.url = "https://www.xiaohongshu.com/explore/" + self.note_id
        self.item = dict(note_id=self.note_id, url=self.url, xsec_token="test=")

    def test_bare_url_and_id_only(self):
        expected = self.url + "?xsec_token=test=&xsec_source=pc_user"
        self.assertEqual(note_url(self.item), expected)
        self.assertEqual(note_url(dict(self.item, url="")), expected)
        self.assertEqual(note_url(dict(self.item, url=expected)), expected)

    def test_source_and_token_from_url(self):
        existing = self.url + "?xsec_token=original%3D&xsec_source=other#part"
        self.assertEqual(note_url(dict(self.item, url=existing)), existing)
        blank = self.url + "?xsec_token=original%3D&xsec_source="
        self.assertEqual(note_url(dict(self.item, url=blank)), blank + "pc_user")

    def test_missing_token(self):
        items = [dict(self.item, xsec_token=value) for value in (None, "", "  ")]
        items.extend([{"url": self.url}, {"url": self.url + "?xsec_token=%20"}])
        self.assertEqual(import_links(items), ([], len(items)))

    def test_missing_token_does_not_discard_valid_duplicate(self):
        missing = dict(self.item, xsec_token=None)
        valid = dict(missing, url=self.url + "?xsec_token=test=")
        self.assertEqual(import_links([missing, valid, self.item]), ([note_url(valid)], 1))

    def test_do_not_attach_to_other_origin_or_note(self):
        for url in [self.url.replace("www.xiaohongshu.com", "example.org"),
                    self.url.replace(self.note_id, "b" * 24)]:
            self.assertEqual(note_url(dict(self.item, url=url)), url)
