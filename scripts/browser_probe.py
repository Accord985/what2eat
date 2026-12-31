"""用 Chrome 播放一条视频，按时间间隔截取播放器画面并保存在本机。"""

import argparse
import math
import json
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, Error


def timeline(video, folder, interval=0.5, limit=360, smart=False):
    """Sample one playback, including streams whose duration is infinite."""
    if __package__:
        from .subtitle_frames import CaptionGate, LoopDetector, boxes_for, decode, refine
    else:
        from subtitle_frames import CaptionGate, LoopDetector, boxes_for, decode, refine
    gate, loop = CaptionGate(), LoopDetector()
    records = []
    captured = []
    if smart:
        case = folder
        folder = case / "screenshots"
        folder.mkdir()
        if __package__:
            from .ocr_probe import caption_loop, prepare_review, recover_empty
        else:
            from ocr_probe import caption_loop, prepare_review, recover_empty
        from rapidocr_onnxruntime import RapidOCR
        video.evaluate("v => v.pause()")
        engine = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1)
    video.evaluate("""(v, smart) => {
        v.loop = false; v.muted = true;
        if (smart) v.playbackRate = 2;
        if (v.seekable.length && v.seekable.start(0) < 0.5) v.currentTime = 0;
        v.play().catch(() => {});
    }""", smart)
    previous = -1
    opening_preview = None
    for i in range(limit):
        target = max(0.05, previous + interval - 0.025)
        t, status = video.evaluate("""(v, [target, previous]) => new Promise(resolve => {
            const start = performance.now();
            const poll = () => {
                const t = v.currentTime;
                if (v.ended || t + 0.25 < previous) return resolve([t, 'end']);
                if (performance.now() - start > 9000) return resolve([t, 'stalled']);
                if (!v.seeking && v.readyState >= 2 && t >= target)
                    return resolve([t, 'capture']);
                setTimeout(poll, 25);
            };
            poll();
        })""", [target, previous])
        if i and i % 100 == 0:
            print(f"已检查 {i} 帧，视频时间 {t:.1f} 秒", flush=True)
        if smart and status == "stalled":
            raise ValueError("视频播放停滞")
        if status != "capture":
            print(status, round(t, 2), "frames", i, flush=True)
            break
        preview = video.screenshot(type="jpeg", quality=88, scale="css", timeout=5000)
        image = decode(preview)
        if smart:
            if i == 0:
                opening_preview = preview
            elif preview != opening_preview:
                opening_preview = None
            elif i >= 20:
                raise ValueError("播放器画面持续静止，请检查封面是否遮挡")
        cut = loop.observe(t, image)
        name = f"shot-{i:04d}-{t:.3f}.jpg"
        if smart and cut is None:
            if not gate.changed(t, image):
                if records and t - records[-1]["time"] < 1.5:
                    previous = t
                    continue
                # Preserve occasional silent actions even with unchanged captions.
                lines = []
            else:
                video.evaluate("v => v.pause()")
                t = video.evaluate("v => v.currentTime")
                name = f"shot-{i:04d}-{t:.3f}.jpg"
                preview = video.screenshot(type="jpeg", quality=90, scale="css", timeout=5000)
                image = decode(preview)
                result, _ = engine(image, use_cls=False)
                gate.update(t, image, boxes_for(result, image.shape[1], image.shape[0]))
                detail = image
                if result:
                    detail = decode(video.screenshot(type="jpeg", quality=90, scale="device", timeout=5000))
                lines = refine(engine, result, image, detail)
                video.evaluate("v => v.play()")
            records.append({"file": name, "time": t, "lines": lines})
            if lines:
                cut = caption_loop(records)
        if cut is not None:
            print(f"检测到重复片段，保留 {cut:.2f} 秒前的内容。")
            records = [r for r in records if r["time"] < cut]
            # Only separate files written by this run, never alter the source video.
            for path in captured:
                if float(path.stem.split("-")[-1]) >= round(cut, 3):
                    (folder / "repeat").mkdir(exist_ok=True)
                    path.rename(folder / "repeat" / path.name)
            break
        (folder / name).write_bytes(preview)
        captured.append(folder / name)
        previous = t
    else:
        print("sampling limit reached")
    video.evaluate("v => v.pause()")
    if smart and records:
        recover_empty(records, folder, engine)
        (case / "ocr-raw.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
        prepare_review(records, folder, case, 12, announce=False)


def capture(video, folder, count):
    duration = video.evaluate("v => v.duration")
    if not isinstance(duration, (int, float)) or not math.isfinite(duration):
        print("播放器没有提供有效时长，按实际播放进度采样前段画面。")
        video.evaluate("v => { v.muted = true; v.loop = false; v.play().catch(() => {}); }")
        target = 0.3
        for i in range(count):
            actual = video.evaluate("""(v, target) => new Promise(resolve => {
                const start = performance.now();
                const poll = () => {
                    if (v.ended || performance.now() - start > 9000) return resolve(null);
                    if (v.readyState >= 2 && v.currentTime >= target)
                        return resolve(v.currentTime);
                    setTimeout(poll, 100);
                };
                poll();
            })""", target)
            if actual is None:
                break
            video.screenshot(path=folder / f"shot-{i:02d}-{actual:.3f}.jpg",
                             type="jpeg", quality=85, timeout=5000)
            target = actual + 2
        video.evaluate("v => v.pause()")
        if not list(folder.glob("shot-*.jpg")):
            raise ValueError("没有检测到播放进度，未截图。")
        return
    if not 0 < duration <= 900:
        raise ValueError("请先播放一条 15 分钟以内的视频。")
    video.evaluate("v => v.pause()")
    for i in range(count):
        t = (i + .5) * duration / count
        video.evaluate("""(v, t) => new Promise((resolve, reject) => {
            const timeout = setTimeout(() => reject(Error('seek timeout')), 10000);
            v.addEventListener('seeked', () => {
                clearTimeout(timeout);
                requestAnimationFrame(() => requestAnimationFrame(resolve));
            }, {once: true});
            v.currentTime = t;
        })""", t)
        actual = video.evaluate("v => v.currentTime")
        if abs(actual - t) > .5:
            raise ValueError("播放器未能定位到目标时间，停止截图。")
        video.screenshot(path=folder / f"shot-{i:02d}-{actual:.3f}.jpg",
                         type="jpeg", quality=85, timeout=5000)


def collect_page(page, root, name=None):
    """单条预览和批处理共用的采集入口，成功后才发布样本目录。"""
    videos = page.locator("video:visible").all()
    with tempfile.TemporaryDirectory(dir=root, prefix=".work-") as work:
        case = Path(work) / "data"
        case.mkdir()
        if len(videos) == 1:
            if __package__:
                from .video_context import inspect_video
            else:
                from video_context import inspect_video
            video = videos[0].element_handle()
            info = inspect_video(video)
            print(info.report())
            timeline(video, case, smart=True, limit=1200)
            if info.captions or info.summary:
                transcript = case / "subtitles.txt"
                transcript.write_text(info.combine(transcript.read_text(encoding="utf8")), encoding="utf8")
        elif not videos and page.locator(".note-slider-img img").count():
            if __package__:
                from .post_probe import picture_post
            else:
                from post_probe import picture_post
            picture_post(page, case)
        else:
            raise ValueError("无法定位唯一视频或图文轮播")
        if not any((case / "selected").glob("*.jpg")):
            raise ValueError("未采集到可用画面")
        final = root / (name or Path(work).name.replace(".work-", "case-", 1))
        if final.exists():
            raise FileExistsError(final)
        case.rename(final)
        return final


def print_review(case):
    print(f'本地预览：python scripts/recipe_probe.py --text "{case / "subtitles.txt"}" --shots "{case / "selected"}"')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-video", type=Path, help="offline local MP4 test")
    parser.add_argument("--frames", type=int, choices=range(1, 13), default=8)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--timeline", action="store_true", help="local half-second sampling, max 360 frames")
    modes.add_argument("--smart", action="store_true", help="detect changed captions and re-read at device resolution")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / ".recipe-test"
    root.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=bool(args.test_video))
        context = browser.new_context(accept_downloads=False, device_scale_factor=2 if args.smart else 1)
        page = context.new_page()
        if args.test_video:
            page.goto(args.test_video.resolve().as_uri())
            page.wait_for_function("document.querySelector('video')?.readyState >= 2")
        else:
            input("请打开小红书或 Instagram 公开帖子，关闭弹窗，视频点播放，图文停在第一页，再按回车。")
            pages = [p for p in context.pages if urlsplit(p.url).hostname in
                     {"www.xiaohongshu.com", "www.rednote.com", "www.instagram.com"} and
                     p.evaluate("document.visibilityState === 'visible'")]
            if len(pages) != 1:
                raise ValueError("请只保留一个可见的帖子页。")
            page = pages[0]
        if args.smart:
            case = collect_page(page, root)
            print_review(case)
            return
        videos = page.locator("video:visible").all()
        if len(videos) != 1:
            raise ValueError("未找到唯一可见播放器，未截图。")
        folder = Path(tempfile.mkdtemp(dir=root, prefix="browser-"))
        print(folder)
        if args.timeline:
            timeline(videos[0].element_handle(), folder)
        else:
            capture(videos[0].element_handle(), folder, args.frames)
        browser.close()
        print("已在本地保存播放器截图。请检查画面是否完整、是否包含私人信息。")


if __name__ == "__main__":
    try:
        main()
    except Error:
        raise SystemExit("浏览器启动、加载、定位或截图失败，未上传任何内容。") from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
