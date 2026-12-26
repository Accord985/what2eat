"""Extract Xiaohongshu and Instagram URLs from local exports."""

import json
from pathlib import Path
import re
from urllib.parse import parse_qs, quote, urlsplit


ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw_data"
OUTPUT = ROOT / "extracted_links"


def instagram_text(text):
    """Some Meta exports store UTF-8 bytes as Latin-1 characters."""
    if not isinstance(text, str):
        return ""
    try:
        return text.encode("latin-1").decode("utf-8").strip()
    except UnicodeError:
        return text.strip()


def instagram_posts(posts, collections):
    """Index by case-sensitive shortcode. Keep captions local and in memory."""
    index = {}
    skipped = 0

    def add(fields, group=None):
        nonlocal skipped
        fields = fields if isinstance(fields, list) else []
        labels = {v["label"]: v for v in fields if isinstance(v, dict)
                  and isinstance(v.get("label"), str)}
        link = labels.get("URL", {})
        raw = link.get("href") or link.get("value")
        match = re.fullmatch(
            r"https://(?:www\.)?instagram\.com/(reel|p|tv)/([\w-]+)/?(?:[?#].*)?",
            raw.strip() if isinstance(raw, str) else "", re.ASCII)
        if not match:
            skipped += 1
            return
        kind, code = match.groups()
        entry = index.setdefault(code, {
            "url": f"https://www.instagram.com/{kind}/{code}/",
            "caption": "", "groups": set(),
        })
        if group:
            entry["groups"].add(group)
        caption = instagram_text(labels.get("Caption", {}).get("value"))
        if len(caption) > len(entry["caption"]):
            entry["caption"] = caption

    for post in posts:
        add(post.get("label_values") if isinstance(post, dict) else None)
    for collection in collections:
        fields = collection.get("label_values") if isinstance(collection, dict) else None
        if not isinstance(fields, list):
            raise ValueError("不支持的 Instagram 收藏夹格式")
        fields = [v for v in fields if isinstance(v, dict)]
        name = next((instagram_text(v.get("value")) for v in fields if v.get("label") == "Name"), "")
        for field in fields:
            if field.get("title") == "Media" and isinstance(field.get("dict"), list):
                for post in field["dict"]:
                    add(post.get("dict") if isinstance(post, dict) else None, name)
    return list(index.values()), skipped


def write_instagram():
    def load(filename):
        path = RAW / filename
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, list):
            raise ValueError(f"不支持的 Instagram 格式：{filename}")
        return data

    posts, collections = load("saved_posts.json"), load("saved_collections.json")
    entries, skipped = instagram_posts(posts, collections)
    recipes = [e for e in entries if any(g.casefold() == "recipe" for g in e["groups"])]
    for label, filename, rows in [("总收藏", "saved_posts.txt", entries),
                                  ("Recipe 分组", "instagram_recipe.txt", recipes)]:
        (OUTPUT / filename).write_text("".join(e["url"] + "\n" for e in rows), encoding="utf-8")
        print(f"Instagram {label}：{len(rows)} 条，含文案 {sum(bool(e['caption']) for e in rows)} 条 → {filename}")
    if skipped:
        print(f"Instagram 跳过缺少有效帖子链接的记录 {skipped} 条")


def has_token(params):
    return any(value.strip() for value in params.get("xsec_token", []))


def note_url(item):
    """Complete an exported XHS URL without changing existing query parameters."""
    url = item.get("url")
    url = url.strip() if isinstance(url, str) else ""
    note_id = item.get("note_id")
    if not url and isinstance(note_id, str) and re.fullmatch(r"[a-fA-F0-9]{24}", note_id):
        url = f"https://www.xiaohongshu.com/explore/{note_id}"
    parts = urlsplit(url)
    match = re.fullmatch(r"/explore/([a-fA-F0-9]{24})/?", parts.path)
    if (parts.scheme != "https" or parts.netloc != "www.xiaohongshu.com"
            or not match or (note_id and match[1] != note_id)):
        return url
    params = parse_qs(parts.query, keep_blank_values=True)
    query = parts.query
    if not has_token(params):
        token = item.get("xsec_token")
        if not isinstance(token, str) or not token.strip():
            return url
        query = "&".join(field for field in query.split("&")
                         if field and field.partition("=")[0] != "xsec_token")
        query += ("&" if query else "") + "xsec_token=" + quote(token.strip(), safe="=")
    if not any(params.get("xsec_source", [])):
        query = "&".join(field for field in query.split("&")
                         if field and field.partition("=")[0] != "xsec_source")
        query += "&xsec_source=pc_user"
    return parts._replace(query=query).geturl()


def import_links(items):
    links = {}
    missing = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        url = note_url(item)
        if not has_token(parse_qs(urlsplit(url).query)):
            missing += 1
            continue
        key = item.get("note_id") or url
        links.setdefault(key if isinstance(key, (str, int)) else url, url)
    return list(links.values()), missing


def main():
    OUTPUT.mkdir(exist_ok=True)
    ig_files = {"saved_posts.json", "saved_collections.json"}
    if any((RAW / name).exists() for name in ig_files):
        try:
            write_instagram()
        except (OSError, ValueError) as exc:
            print(f"Instagram 处理失败：{exc}")
    for path in sorted(RAW.glob("*.json")):
        if path.name in ig_files:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                print(f"跳过不支持的格式：{path.name}")
                continue
            links, missing = import_links(items)
            destination = OUTPUT / (path.stem + ".txt")
            destination.write_text("".join(link + "\n" for link in links), encoding="utf-8")
            print(f"{path.name}：提取 {len(links)} 条链接，已跳过缺少令牌的记录 {missing} 条 → {destination.name}")
        except (OSError, ValueError) as exc:
            print(f"处理失败：{path.name}（{exc}）")


if __name__ == "__main__":
    main()
