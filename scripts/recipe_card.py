"""将识别草稿整理成做饭时看的 Markdown，合集按菜名或技法折叠。只使用本地文件。"""

import argparse
from html import escape
import json
from pathlib import Path
import re


def text(value):
    if value is None or isinstance(value, (dict, list)):
        return ""
    return escape(" ".join(str(value).split())).replace("[", "&#91;").replace("]", "&#93;")


def ingredient(item):
    if not isinstance(item, dict):
        return text(item)
    name, amount = text(item.get("名称")), text(item.get("用量"))
    if amount in {"未知", "未注明", "无明确用量", "未说明"}:
        amount = ""
    return " ".join(filter(None, [name, amount]))


def photo(path, label):
    if isinstance(path, str) and re.fullmatch(r"photos/[\w-]+\.jpg", path):
        return f"  [{label}]({path})"
    return ""


def render_card(draft):
    dishes = draft.get("菜谱") or []
    skills = draft.get("技法") or []
    total = len(dishes) + len(skills)
    pending = draft.get("待确认") or []
    if draft.get("分类") == "无关" or (not total and not pending):
        return ""
    lines = [] if total else ["# 待确认素材", "", text(draft.get("理由")), ""]
    if total > 1:
        counts = [f"{len(items)} {label}" for items, label in
                  [(dishes, "道菜"), (skills, "项技法")] if items]
        lines.extend(["# " + " · ".join(counts), ""])
    for entries, title, ingredients in [
            (dishes, "菜名", "食材"), (skills, "名称", "适用食材")]:
        for entry in entries:
            name = text(entry[title])
            if total > 1:
                lines.extend([f"<details><summary><strong>{name}</strong></summary>", ""])
            else:
                lines.extend([f"# {name}", ""])
            minutes = entry.get("总耗时分钟")
            meta = [text(entry.get("份量")), f"{minutes} 分钟" if isinstance(minutes, (int, float))
                    and minutes > 0 else "", text(entry.get("难度"))]
            top = " · ".join(filter(None, meta))
            top += photo(entry.get("成品图"), "成品图") or photo(entry.get("完成图"), "效果图")
            if top:
                lines.extend([top.strip(), ""])
            items = list(filter(None, (ingredient(i) for i in entry.get(ingredients, []))))
            if len("、".join(items)) > 95:
                lines.extend([f"<details><summary>{ingredients}与用量（{len(items)} 项）</summary>", ""])
                lines.extend(f"- {item}" for item in items)
                lines.extend(["", "</details>", ""])
            elif items:
                lines.extend([f"**{ingredients}**　" + "、".join(items), ""])
            tools = dict.fromkeys(filter(None, (text(t) for t in entry.get("厨具") or [])))
            if tools:
                lines.extend(["**厨具**　" + "、".join(tools), ""])
            lines.extend(["**步骤**", ""])
            seen = [entry.get("成品图"), entry.get("完成图")]
            for i, step in enumerate(entry["步骤"], 1):
                action = text(step.get("操作") if isinstance(step, dict) else step)
                path = step.get("完成图") if isinstance(step, dict) else None
                link = photo(path, "看图") if isinstance(path, str) and path not in seen else ""
                if link:
                    seen.append(path)
                lines.append(f"{i}. {action or '步骤待核对'}{link}")
            lines.append("")
            if total > 1:
                lines.extend(["</details>", ""])
    if pending:
        lines.extend([f"## {len(pending)} 项待确认", ""])
        lines.extend(f"{i}. {text(item)}" for i, item in enumerate(pending, 1))
        lines.extend(["", "请按序号回复修改意见，或直接修改上方内容。核对无误后回复「确认」。", ""])
    lines.append("[查看原稿](draft.json)")
    return "\n".join(lines) + "\n"


def write_card(folder, draft):
    card = render_card(draft)
    path = folder / "recipe.md"
    if card and not path.exists():
        with path.open("x", encoding="utf-8") as stream:
            stream.write(card)
    if card and draft.get("待确认"):
        print(path)
        current = path.read_text(encoding="utf-8-sig")
        print(current)
        if "项待确认，查看原稿" in current:
            for index, item in enumerate(draft["待确认"], 1):
                print(f"{index}. {item}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+", help="含 draft.json 的样本目录")
    args = parser.parse_args()
    for folder in args.folders:
        draft = json.loads((folder / "draft.json").read_text(encoding="utf-8-sig"))
        write_card(folder, draft)


if __name__ == "__main__":
    main()
