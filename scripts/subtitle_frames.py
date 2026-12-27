"""用低分辨率预览检测重播和字幕变化，只在需要时复读高分辨率文字区域。"""

from collections import deque

import cv2
import numpy as np


def decode(data):
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("无法解码播放器画面")
    return frame


class LoopDetector:
    """Require a moving sequence, not just one repeated shot of the dish."""

    def __init__(self):
        self.opening = []
        self.tail = deque(maxlen=12)

    def observe(self, t, image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        thumb = cv2.resize(gray, (16, 24), interpolation=cv2.INTER_AREA).astype(float)
        if len(self.opening) < 12:
            self.opening.append((t, thumb))
            return None
        self.tail.append((t, thumb))
        if len(self.tail) < 12 or self.tail[0][0] - self.opening[0][0] < 12:
            return None
        original = np.stack([a for _, a in self.opening])
        if np.max(np.abs(original - original[0]).mean((1, 2))) < 18:
            return None
        distances = [np.abs(a-b).mean() for (_, a), (_, b) in zip(self.opening, self.tail)]
        if np.median(distances) < 8 and sum(d < 15 for d in distances) >= 10:
            return self.tail[0][0]
        return None


def mask(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    kernel = np.ones((7, 7), np.uint8)
    contrast = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    return (gray > 175) & (contrast > 45)


def boxes_for(result, width, height):
    boxes = []
    for points, text, _ in result or []:
        if len(text.strip()) < 3 or "COPYRIGHT" in text.upper():
            continue
        x, y, w, h = cv2.boundingRect(np.array(points, dtype=np.float32))
        boxes.append((max(0, x-3), max(0, y-2), min(width, x+w+3), min(height, y+h+2)))
    return boxes


class CaptionGate:
    def __init__(self):
        self.boxes = []
        self.last = None
        self.time = None

    def update(self, t, preview, boxes):
        self.time, self.last, self.boxes = t, mask(preview), boxes

    def changed(self, t, preview):
        # Re-detect periodically even when text moved outside the old boxes.
        if self.time is None or t-self.time >= 4 or not self.boxes:
            return True
        current = mask(preview)
        if current.shape != self.last.shape:
            return True
        informative = False
        for x, y, x2, y2 in self.boxes:
            a, b = self.last[y:y2, x:x2], current[y:y2, x:x2]
            if a.sum() < 35:
                continue
            informative = True
            if 2 * (a & b).sum() < .64 * (a.sum() + b.sum()):
                return True
        return not informative


def refine(engine, result, preview, detail):
    """Map each detected line to the same paused video frame at device scale."""
    sy, sx = (a/b for a, b in zip(detail.shape[:2], preview.shape[:2]))
    lines = []
    for points, text, score in result or []:
        x, y, w, h = cv2.boundingRect(np.array(points, dtype=np.float32))
        crop = detail[max(0, int(y*sy)-2):int((y+h)*sy)+2,
                      max(0, int(x*sx)-3):int((x+w)*sx)+3]
        line = {"text": text, "confidence": round(float(score), 3)}
        if crop.size and len(text.strip()) >= 2 and sx > 1:
            reread, _ = engine(crop, use_det=False, use_cls=False)
            if reread:
                fine, confidence = reread[0][:2]
                if fine.strip() and confidence >= .65:
                    line.update(original=text, text=fine.strip(), confidence=round(float(confidence), 3))
        lines.append(line)
    return lines
