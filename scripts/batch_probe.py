"""从链接或逐行链接文件批量识别收藏。按帖子去重，复用本地采样，单条失败不影响后续处理。"""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qs

from .extract_links import RAW, note_url
from .recipe_card import write_card
from .recipe_probe import ROOT, combine_transcripts, read_shots, review_payload, send


def resolve_link(link, notes):
    parts = urlsplit(link)
    if parts.scheme != "https":
        raise ValueError("仅处理 HTTPS 链接")
    if parts.netloc in {"www.xiaohongshu.com", "www.rednote.com"}:
        match = re.fullmatch(r"/explore/([a-f0-9]{24})/?", parts.path)
        if match:
            code = match[1]
            if not parse_qs(parts.query).get("xsec_token"):
                link = notes.get(code, link)
            return "xhs-" + code, link
    if parts.netloc == "www.instagram.com":
        match = re.fullmatch(r"/(reels?|p|tv)/([A-Za-z0-9_-]{1,64})/?", parts.path)
        if match:
            kind, code = match.groups()
            kind = "reel" if kind == "reels" else kind
            # Windows 文件名不区分大小写，保留短码的大小写信息。
            return "ig-" + code.encode().hex(), f"https://www.instagram.com/{kind}/{code}/"
    raise ValueError("不支持的帖子链接")


def exported_notes():
    notes = {}
    for path in sorted(RAW.glob("xhs*.json")):
        for item in json.loads(path.read_text(encoding="utf-8-sig"))["items"]:
            url = note_url(item)
            parts = urlsplit(url)
            if (parts.scheme == "https" and parts.netloc == "www.xiaohongshu.com"
                    and parts.path.rstrip("/") == "/explore/" + str(item.get("note_id"))
                    and parse_qs(parts.query).get("xsec_token")):
                notes[item["note_id"]] = url
    return notes


def collect(browser, url, root, name, probe_only=False):
    from .browser_probe import collect_page
    context = browser.new_context(accept_downloads=False, device_scale_factor=2)
    try:
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=35000)
        page.locator("video:visible, .swiper-slide-active .note-slider-img img").first.wait_for(timeout=15000)
        page.wait_for_timeout(1800)
        if urlsplit(page.url).hostname not in {"www.xiaohongshu.com", "www.rednote.com", "www.instagram.com"}:
            raise ValueError("跳转到未知页面")
        if urlsplit(page.url).hostname == "www.instagram.com":
            page.keyboard.press("Escape")
        page.mouse.move(1, 1)
        video = page.locator("video:visible")
        if video.count() == 1:
            if video.evaluate("""v => {
                const r = v.getBoundingClientRect();
                return [...document.querySelectorAll('[role=dialog]')].some(d => {
                    const box = d.getBoundingClientRect();
                    return !d.contains(v) && box.width && box.height &&
                        box.left < r.right && box.right > r.left &&
                        box.top < r.bottom && box.bottom > r.top;
                });
            }"""):
                raise ValueError("弹窗遮挡视频")
            # 只调用 HTML video.play() 有时会让网页播放器的封面一直挡在上面。
            if video.evaluate("v => v.paused || !!v.closest('.xgplayer-nostart')"):
                box = video.bounding_box()
                page.mouse.click(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                page.mouse.move(1, 1)
            video.evaluate("v => {v.muted=true; v.play().catch(()=>{});}")
            page.wait_for_function('document.querySelector("video")?.readyState >= 2', timeout=16000)
        if probe_only:
            from .video_context import inspect_video
            if not video.count() and page.locator(".note-slider-img img").count():
                return "图文，跳过视频检查"
            if video.count() != 1:
                raise ValueError("无法定位唯一视频")
            info = inspect_video(video.element_handle())
            if info.failed:
                raise ValueError(info.report())
            return info.report()
        collect_page(page, root, name)
    finally:
        context.close()


TOTAL = re.compile(r"[0-9一二三四五六七八九十两]+\s*(?:道|款|种)(?!工序)")
FIRST = re.compile(r"第\s*[1一]\s*(?:道|款|种)")


def blind_inputs(case, images):
    """从逐帧 OCR 重建盲测输入，不取帖子正文、图文封面和视频片头。"""
    from .ocr_probe import caption_loop, subtitles
    rows = [json.loads(line) for line in
            (case / "ocr-raw.jsonl").read_text(encoding="utf8").splitlines()]
    pages = images[0][1].name.startswith("page-")
    if not pages:
        cut = caption_loop(rows)
        if cut is not None:
            rows = [r for r in rows if r["time"] < cut]
    # 有片头介绍的合集常先播放成品预告，再显示第一道菜的起始卡片。
    intro = max([3] + [r["time"] for r in rows if r["time"] <= 15 and
                       any(FIRST.search(line["text"]) for line in r["lines"])])
    # 循环播放有时会让最后一张截图已经回到片头。
    opening = {line["text"] for row in rows if row["time"] < intro
               for line in row["lines"] if len(line["text"]) >= 5}
    kept = []
    allowed = set()
    for row in rows:
        if (pages and row["time"] == 1) or (not pages and row["time"] < intro):
            continue
        if not pages and any(line["text"] in opening for line in row["lines"]):
            continue
        if any(TOTAL.search(line["text"]) or TOTAL.search(line.get("original", ""))
               for line in row["lines"]):
            continue
        kept.append(row)
        allowed.add(round(row["time"], 3))
    filtered = []
    for label, path in images:
        if float(path.stem.split("-")[-1]) in allowed:
            filtered.append((label, path))
    if pages:
        content = "\n".join(f"第{r['time']}页\n" + "\n".join(
            line["text"] for line in r["lines"]) for r in kept)
    else:
        content = subtitles(kept)
    if not filtered and not content.strip():
        raise ValueError("盲测过滤后无可用内容")
    return content, filtered


def process(case, submit, blind=False):
    for file in ("draft.json", "skipped.json"):
        if (case / file).exists():
            saved = json.loads((case / file).read_text(encoding="utf8"))
            if file == "draft.json":
                write_card(case, saved)
            return "已有" + describe(saved)
    if (case / "usage.json").exists():
        return "已有计费记录，需核对"
    content = (case / "subtitles.txt").read_text(encoding="utf8")
    images = read_shots(case / "selected")
    if blind:
        content, images = blind_inputs(case, images)
    elif (case / "asr.txt").is_file() and not images[0][1].name.startswith("page-"):
        content = combine_transcripts(content, case / "asr.txt")
    payload = review_payload(content, images)
    if blind:
        payload["max_tokens"] = 16000 if len(content) > 6000 else 10000
    if not submit:
        return f"待提交，{len(images)} 张，{len(content)} 字符"
    result = send(payload, case, blind=blind)
    return describe(result)


def describe(result):
    names = [r["菜名"] for r in result.get("菜谱", [])]
    techniques = [t["名称"] for t in result.get("技法", [])]
    if not names and not techniques:
        return result["分类"]
    return (f"{result['分类']}，{len(names)} 道菜，{len(techniques)} 项技法　"
            + "、".join(names + techniques))


def run(links, root, notes, fetch, submit=False, blind=False, probe_only=False):
    if not probe_only:
        root.mkdir(parents=True, exist_ok=True)
    seen = set()
    failed = 0
    for index, link in enumerate(links, 1):
        if not link.strip():
            continue
        stage = "解析"
        try:
            key, url = resolve_link(link.strip(), notes)
            if key in seen:
                continue
            seen.add(key)
            case = root / ("case-" + key)
            print(index, case.name, flush=True)
            if probe_only:
                stage = "平台检查"
                print(fetch(url, root, case.name), flush=True)
                continue
            if not case.exists():
                stage = "采集"
                fetch(url, root, case.name)
            stage = "识别"
            status = process(case, submit, blind)
            print(status, flush=True)
            if status.startswith("已有计费"):
                failed += 1
        except Exception as exc:
            # 浏览器异常中可能带有完整链接及访问参数。
            reason = str(exc) if type(exc) is ValueError and "http" not in str(exc) else type(exc).__name__
            print(f"第 {index} 条{stage}失败，{reason}", flush=True)
            failed += 1
    print(f"去重后 {len(seen)} 条，失败或需核对 {failed} 条")
    return failed


def main():
    from contextlib import ExitStack
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("links", nargs="*")
    parser.add_argument("--file", type=Path, help="UTF-8，每行一个公开帖子链接")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--send", action="store_true", help="谷时提交，每条新素材一次付费请求")
    modes.add_argument("--probe-only", action="store_true", help="只检查网页字幕轨和 AI 总结，不截图、不提交")
    parser.add_argument("--blind", action="store_true", help="排除正文、图文首页、视频前3秒和含数量提示的帧")
    args = parser.parse_args()
    if args.file:
        args.links.extend(args.file.read_text(encoding="utf-8-sig").splitlines())
    if not args.links:
        parser.error("请提供链接或 --file")
    with ExitStack() as stack:
        browser = None

        def fetch(url, root, name):
            nonlocal browser
            if browser is None:
                from playwright.sync_api import sync_playwright
                pw = stack.enter_context(sync_playwright())
                browser = pw.chromium.launch(channel="chrome", headless=True)
                stack.callback(browser.close)
            return collect(browser, url, root, name, args.probe_only)

        return int(bool(run(args.links, ROOT / ".recipe-test", exported_notes(), fetch,
                            args.send, args.blind, args.probe_only)))


if __name__ == "__main__":
    raise SystemExit(main())
