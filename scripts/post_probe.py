"""按轮播顺序截取小红书图文笔记，在本地逐页 OCR 并保留页码。"""

import json

if __package__:
    from .ocr_probe import recognize
else:
    from ocr_probe import recognize


def picture_post(page, folder):
    active = page.locator(".swiper-slide-active .note-slider-img img").first
    active.wait_for(timeout=6000)
    total = active.evaluate("""img => {
        const slides = img.closest('.swiper-slide').parentElement.children;
        return new Set(Array.from(slides, s => s.dataset.swiperSlideIndex).filter(Boolean)).size;
    }""")
    if not total:
        raise ValueError("无法确认图文页数，未提交。")
    shots = []
    for index in range(total):
        page.wait_for_function("""n => {
            const img = document.querySelector('.swiper-slide-active .note-slider-img img');
            return img && img.naturalWidth && Number(img.closest('.swiper-slide').dataset.swiperSlideIndex) === n;
        }""", arg=index, timeout=6000)
        path = folder / f"page-{index+1:03d}.jpg"
        # 单独显示已加载的图片，避免翻页控件及悬浮放大镜遮住配方。
        url = active.evaluate("img => img.currentSrc")
        if not url.startswith("https://"):
            raise ValueError("无法确定图文图片地址")
        viewer = page.context.new_page()
        try:
            viewer.set_content('<style>body{margin:0}</style><img style="width:540px">')
            image = viewer.locator("img")
            image.evaluate("(img,url)=>{img.src=url;return img.decode()}", url)
            image.screenshot(path=str(path), quality=94, type="jpeg", scale="device")
        finally:
            viewer.close()
        shots.append((index+1, path))
        if index+1 < total:
            moved = active.evaluate("""(img, n) => {
                const swiper = img.closest('.swiper-slide').parentElement.parentElement.swiper;
                if (!swiper || !swiper.slideNext || swiper.realIndex !== n) return false;
                swiper.slideNext();
                return true;
            }""", index)
            if moved:
                page.wait_for_timeout(650)
                continue
            box = active.bounding_box()
            y = box["y"] + box["height"] * .5
            page.mouse.move(box["x"] + box["width"]*.85, y)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"]*.15, y, steps=12)
            page.mouse.up()
            page.wait_for_timeout(600)
    raw = folder / "ocr-raw.jsonl"
    recognize(shots, raw)
    records = [json.loads(s) for s in raw.read_text(encoding="utf-8").splitlines()]
    selected = folder / "selected"
    selected.mkdir(exist_ok=True)
    text = []
    for i, row in enumerate(records, 1):
        text.append(f"第{i}页")
        text.extend(line["text"] for line in row["lines"])
        if i <= 12:
            (selected / row["file"]).write_bytes((folder / row["file"]).read_bytes())
    caption = page.locator("#detail-desc").first
    if caption.count():
        text.append(caption.inner_text())
    transcript = folder / "subtitles.txt"
    transcript.write_text("\n".join(text), encoding="utf-8")
    print(f'共 {total} 页，已本地识别。预览命令：python scripts/recipe_probe.py --text "{transcript}" --shots "{selected}"')
