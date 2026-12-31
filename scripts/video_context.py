"""检查网页播放器公开的字幕轨和已展示的 AI 总结，将可读内容附到 OCR 稿中。"""

from dataclasses import dataclass
import html
import re


PROBE = r"""async video => {
    const tracks = Array.from(video.textTracks).filter(t =>
        ['subtitles', 'captions'].includes(t.kind));
    const disabled = tracks.filter(t => t.mode === 'disabled');
    try {
        for (const t of disabled) t.mode = 'hidden';
        for (let i = 0; i < 10 && tracks.some(t => !t.cues?.length); i++)
            await new Promise(resolve => setTimeout(resolve, 100));
        const scope = video.closest('article, .note-container, main') || document;
        let summary = '';
        for (const el of scope.querySelectorAll(
            '[class*="ai-summary" i], [data-testid*="ai-summary" i], [aria-label="AI总结"], [aria-label="AI summary" i]'
        )) {
            if (!el.getClientRects().length || getComputedStyle(el).visibility !== 'visible' ||
                el.closest('button, [role=button], [class*="comment" i], [class*="description" i]')) continue;
            const label = /^AI\s*(?:视频总结|总结|摘要|video summary|summary)\s*[:：]?\s*/i;
            const text = el.innerText?.trim() || '';
            if (!label.test(text) && !label.test(el.getAttribute('aria-label') || '')) continue;
            const body = text.replace(label, '').trim();
            if (body.length >= 8 && body.length <= 2000 && !/生成中|点击生成|generating/i.test(body)) {
                summary = body;
                break;
            }
        }
        const readable = tracks.filter(t => t.cues?.length);
        const preferred = readable.find(t => /^zh/i.test(t.language)) ||
            readable.find(t => t.mode === 'showing') || readable[0];
        const cues = Array.from(preferred?.cues || [], c => [c.startTime, c.text || '']);
        return {count: tracks.length, cues, summary};
    } finally {
        for (const t of disabled) t.mode = 'disabled';
    }
}"""


@dataclass
class VideoContext:
    tracks: int = 0
    captions: tuple[str, ...] = ()
    summary: str = ""
    failed: bool = False

    def report(self):
        if self.failed:
            return "平台检查失败"
        return (f"字幕轨 {self.tracks} 条，可读字幕 {len(self.captions)} 句，"
                f"AI 总结{'可读' if self.summary else '未读到'}")

    def combine(self, ocr):
        text = ocr
        for heading, lines in (("平台字幕（秒）", self.captions),
                               ("平台 AI 总结（仅供定位，需核对原片）", [self.summary])):
            prefix = f"\n\n【{heading}】\n"
            for line in lines:
                if not line:
                    continue
                if len(text) + len(prefix) + len(line) > 16000:
                    break
                text += prefix + line
                prefix = "\n"
        return text


def inspect_video(video):
    try:
        data = video.evaluate(PROBE)
        captions = {}
        for start, raw in data["cues"]:
            clean = html.unescape(re.sub(r"<[^>]+>", "", raw))
            clean = " ".join(clean.split())
            if clean:
                captions[f"{start:.2f}s {clean}"] = None
        return VideoContext(data["count"], tuple(captions), data["summary"])
    except Exception:
        # 可选信息读取失败时仍可截图。浏览器异常可能含访问参数。
        return VideoContext(failed=True)
