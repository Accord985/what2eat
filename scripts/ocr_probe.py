"""用本地 RapidOCR 读取视频截图中的字幕，合并重复文字并挑选需要复核的关键帧。"""

import argparse
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import shutil
import tempfile
from time import monotonic
import unicodedata

if __package__:
    from .recipe_probe import ROOT
    from .sampling_probe import frames
else:
    from recipe_probe import ROOT
    from sampling_probe import frames


def recognize(shots, target):
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1)
    start = monotonic()
    with target.open("w", encoding="utf-8") as stream:
        for index, (t, path) in enumerate(shots, 1):
            result, _ = engine(str(path), use_cls=False)
            lines = [{"text": text.strip(), "confidence": round(float(score), 3)}
                     for _, text, score in result or [] if text.strip()]
            record = {"time": t, "file": path.name, "lines": lines}
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            if index % 50 == 0:
                stream.flush()
                print(f"{index}/{len(shots)}")
    print(f"{len(shots)} frames in {monotonic()-start:.1f}s")


AMOUNT = re.compile(r"\d+(?:[.,]\d+)?|[一二三四五六七八九十两半]+(?=勺|碗|杯|克|斤|分|小时|秒)")
SUSPECT = re.compile(r"[日目口OIlB〇][到至~～–-]\d|\d[到至~～–-][日目口OIlB〇]|\d[OIlB](?=\d|克|℃|°|分钟|小时)")


def key(text):
    return re.sub(r"[\s，,。·、!！]", "", unicodedata.normalize("NFKC", text).casefold())


def similar(a, b):
    if a == b:
        return True
    return (len(a) >= 6 and AMOUNT.findall(a) == AMOUNT.findall(b)
            and SequenceMatcher(None, a, b).ratio() >= .87)


def subtitles(records):
    """Keep adjacent repeats together, retaining disagreements about quantities."""
    groups = []
    active = []
    for row in records:
        t = row["time"]
        active = [g for g in active if t - g["end"] <= 1.25]
        for line in row["lines"]:
            text = line["text"]
            normalized = key(text)
            if (not re.search(r"[a-z\u3400-\u9fff°℃%]", normalized)
                    or re.search(r"^.{0,2}cop.{0,9}ght|^@\w+$", normalized)):
                continue
            match = next((g for g in active if similar(g["key"], normalized)), None)
            if match is None:
                match = dict(start=t, end=t, text=text, key=normalized, score=line["confidence"])
                active.append(match)
                groups.append(match)
            match["end"] = t
            if line["confidence"] > match["score"]:
                match.update(text=text, key=normalized, score=line["confidence"])
    return "\n".join(f"[{g['start']:.2f}–{g['end']:.2f}s] "
                     f"{'【数字待核】' if SUSPECT.search(g['text']) else ''}{g['text']}"
                     for g in groups)


def visual_changes(records, source):
    """Measure changes near the centre, including silent actions without new captions."""
    import cv2

    previous = None
    for row in records:
        frame = cv2.imread(str(source / row["file"]), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            raise ValueError(f"无法解码 {row['file']}")
        thumb = cv2.resize(frame, (24, 32), interpolation=cv2.INTER_AREA)[6:26, 3:21]
        if previous is not None:
            row["change"] = float(cv2.absdiff(thumb, previous).mean())
        previous = thumb


def keyframes(records, count):
    """Spread samples over time and favour transitions and quantitative captions."""
    if len(records) <= count:
        return records
    chosen = [records[0], records[-1]]
    # High OCR confidence cannot rule out systematic errors such as 8 → 日.
    last_suspect = -float("inf")
    for row in records[1:-1]:
        if len(chosen) >= min(count, 2 + max(1, count // 3)):
            break
        if any(SUSPECT.search(line["text"]) for line in row["lines"]):
            if row["time"] - last_suspect > 2:
                chosen.append(row)
            last_suspect = row["time"]
    weights = []
    previous = set()
    for row in records:
        lines = row["lines"]
        words = {key(line["text"]) for line in lines}
        text = " ".join(sorted(words))
        score = 1.0
        if not words or words != previous:
            score += .6
        if re.search(r"勺|克|分钟|小时|秒|°|℃|\d\s*g\b", text):
            score += .8
        if any(line["confidence"] < .85 and AMOUNT.search(line["text"]) for line in lines):
            score += .4
        if re.search(r"\d+(?:到|至|[-~–])\d+|\d+°", text):
            score += 1
        weights.append(score + min(3, row.get("change", 0) / 30))
        previous = words
    while len(chosen) < count:
        def priority(index):
            return weights[index] * min(abs(records[index]["time"] - r["time"]) for r in chosen)
        chosen.append(records[max(range(len(records)), key=priority)])
    return sorted(chosen, key=lambda row: row["time"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--end", type=float, required=True, help="last timestamp before playback repeats")
    parser.add_argument("--frames", type=int, choices=range(2, 13), default=12)
    args = parser.parse_args()
    shots = frames(args.folder, args.end)
    if not shots or len({t for t, _ in shots}) != len(shots):
        parser.error("找不到截图或存在重复时间点，请使用单次 --timeline 输出。")
    root = ROOT / ".recipe-test"
    root.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=root, prefix="ocr-"))
    raw = out / "ocr-raw.jsonl"
    recognize(shots, raw)
    records = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines()]
    prepare_review(records, args.folder, out, args.frames)


def prepare_review(records, source, out, count):
    visual_changes(records, source)
    text = subtitles(records)
    (out / "subtitles.txt").write_text(text, encoding="utf-8")
    selected = out / "selected"
    selected.mkdir()
    for i, row in enumerate(keyframes(records, count)):
        shutil.copyfile(source / row["file"], selected / f"shot-{i:02d}-{row['time']:.3f}.jpg")
    print(f"本地预览 {out}，字幕 {len(text)} 字符，未上传。")
    caption = f'--text "{out / "subtitles.txt"}" ' if text else ""
    print(f'python scripts/recipe_probe.py {caption}--shots "{selected}"')


if __name__ == "__main__":
    main()
