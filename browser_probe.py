"""Capture a single user-selected, playable video locally. No model access."""
import argparse
import math
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, Error


def timeline(video, folder, interval=0.5, limit=360):
    """Sample one playback, including streams whose duration is infinite."""
    video.evaluate("""v => {
        v.loop = false; v.muted = true;
        if (v.seekable.length && v.seekable.start(0) < 0.5) v.currentTime = 0;
        v.play().catch(() => {});
    }""")
    previous = -1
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
        if status != "capture":
            print(status, round(t, 2), "frames", i, flush=True)
            break
        video.screenshot(path=folder / f"shot-{i:04d}-{t:.3f}.jpg",
                         type="jpeg", quality=88, timeout=5000)
        previous = t
    else:
        print("sampling limit reached")
    video.evaluate("v => v.pause()")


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-video", type=Path, help="offline local MP4 test")
    parser.add_argument("--frames", type=int, choices=range(1, 13), default=8)
    parser.add_argument("--timeline", action="store_true", help="local half-second sampling, max 360 frames")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / ".recipe-test"
    root.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=bool(args.test_video))
        context = browser.new_context(accept_downloads=False)
        page = context.new_page()
        if args.test_video:
            page.goto(args.test_video.resolve().as_uri())
            page.wait_for_function("document.querySelector('video')?.readyState >= 2")
        else:
            input("请在新窗口粘贴小红书公开分享链接，无需登录。播放后关闭弹窗并回到终端按回车。无法播放请按 Ctrl+C。")
            pages = [p for p in context.pages if urlsplit(p.url).hostname in
                     {"www.xiaohongshu.com", "www.rednote.com"} and
                     p.evaluate("document.visibilityState === 'visible'")]
            if len(pages) != 1:
                raise ValueError("请只保留一个可见的小红书笔记页。")
            page = pages[0]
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
