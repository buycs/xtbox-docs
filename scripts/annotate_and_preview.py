#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
零误差标注画框 + 压缩 WebP + 生成可视化验收页 scripts/preview.html

功能：
1. 读取 scripts/shots.json 与 scripts/raw/ 下原图及坐标文件
   - Android：解析 ui.xml bounds="[x1,y1][x2,y2]"，支持 text / text_any / text_prefix /
     content_desc / content_desc_any 与 expand_to_parent（防撑满整屏）
   - Web：读取 .bounds.json（物理像素坐标）
2. 支持可选 scripts/overrides.json 手动微调坐标：{"shot-id": {"1": [x1, y1, x2, y2]}}
3. 任一标注未命中时在终端明确打印 shot id 与 label，并在 preview.html 高亮告警
4. 使用 Pillow 渲染：高对比圆角框（#D9483B，线宽 5）+ 实心圆形序号徽章（白字粗体，避让边缘）
   + 圆角阴影 + 浅灰留白边框
5. 等比缩放最大宽 1080px，自适应调整 WebP 质量确保 <= 150KB
6. 输出 docs/public/images/listen/<id>.webp 及 scripts/preview.html
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
SHOTS_JSON = SCRIPT_DIR / "shots.json"
RAW_DIR = SCRIPT_DIR / "raw"
OVERRIDES_JSON = SCRIPT_DIR / "overrides.json"
PREVIEW_HTML = SCRIPT_DIR / "preview.html"

BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
CIRCLED_NUMS = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨"]


def hex_to_rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    c = color.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


def load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path(r"C:\Windows\Fonts\msyhbd.ttc"),
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def parse_bounds(raw: str | None) -> tuple[int, int, int, int] | None:
    if not raw:
        return None
    m = BOUNDS_RE.match(raw.strip())
    if not m:
        return None
    x1, y1, x2, y2 = (int(v) for v in m.groups())
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def clamp_box(
    box: tuple[int, int, int, int], width: int, height: int
) -> tuple[int, int, int, int] | None:
    x1, y1, x2, y2 = box
    x1 = max(0, min(width - 1, x1))
    y1 = max(0, min(height - 1, y1))
    x2 = max(0, min(width, x2))
    y2 = max(0, min(height, y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def area_of(box: tuple[int, int, int, int]) -> int:
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def load_xml_nodes(xml_path: Path) -> tuple[list[ET.Element], dict[ET.Element, ET.Element]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    parent_map: dict[ET.Element, ET.Element] = {}
    nodes: list[ET.Element] = []
    for parent in root.iter():
        nodes.append(parent)
        for child in parent:
            parent_map[child] = parent
    return nodes, parent_map


def match_xml_node(
    nodes: list[ET.Element], ann: dict[str, Any], img_w: int, img_h: int
) -> list[ET.Element]:
    """按匹配规则返回命中的节点列表（优先精确匹配）。"""
    mtype = ann.get("match_type")
    exact_hits: list[ET.Element] = []
    fuzzy_hits: list[ET.Element] = []

    def is_valid(node: ET.Element) -> bool:
        b = parse_bounds(node.attrib.get("bounds"))
        return b is not None and clamp_box(b, img_w, img_h) is not None

    if mtype == "text":
        target = str(ann.get("value", "")).strip()
        for n in nodes:
            if not is_valid(n):
                continue
            txt = n.attrib.get("text", "").strip()
            if txt == target:
                exact_hits.append(n)
            elif target and target in txt:
                fuzzy_hits.append(n)
    elif mtype == "text_any":
        values = [str(v).strip() for v in ann.get("values", []) if str(v).strip()]
        for n in nodes:
            if not is_valid(n):
                continue
            txt = n.attrib.get("text", "").strip()
            if txt in values:
                exact_hits.append(n)
            elif any(v in txt for v in values):
                fuzzy_hits.append(n)
    elif mtype == "text_prefix":
        prefix = str(ann.get("value", "")).strip()
        for n in nodes:
            if not is_valid(n):
                continue
            txt = n.attrib.get("text", "").strip()
            if txt.startswith(prefix):
                exact_hits.append(n)
    elif mtype == "content_desc":
        target = str(ann.get("value", "")).strip()
        for n in nodes:
            if not is_valid(n):
                continue
            desc = n.attrib.get("content-desc", "").strip()
            if desc == target:
                exact_hits.append(n)
            elif target and target in desc:
                fuzzy_hits.append(n)
    elif mtype == "content_desc_any":
        values = [str(v).strip() for v in ann.get("values", []) if str(v).strip()]
        for n in nodes:
            if not is_valid(n):
                continue
            desc = n.attrib.get("content-desc", "").strip()
            if desc in values:
                exact_hits.append(n)
            elif any(v in desc for v in values):
                fuzzy_hits.append(n)

    return exact_hits if exact_hits else fuzzy_hits


def smart_expand_parent(
    node: ET.Element,
    parent_map: dict[ET.Element, ET.Element],
    img_w: int,
    img_h: int,
) -> tuple[int, int, int, int] | None:
    """
    向上扩展父容器，防止命中整屏根节点。
    阈值：容器面积 <= 整屏 38% 且 高度 <= 整屏 48%。
    """
    orig_box = parse_bounds(node.attrib.get("bounds"))
    if not orig_box:
        return None
    orig_box = clamp_box(orig_box, img_w, img_h)
    if not orig_box:
        return None

    screen_area = img_w * img_h
    max_area = screen_area * 0.38
    max_h = img_h * 0.48
    orig_area = area_of(orig_box)

    best_box = orig_box
    cur = node
    for _ in range(4):
        parent = parent_map.get(cur)
        if parent is None:
            break
        pb = parse_bounds(parent.attrib.get("bounds"))
        if pb is None:
            cur = parent
            continue
        pb = clamp_box(pb, img_w, img_h)
        if pb is None:
            cur = parent
            continue

        pa = area_of(pb)
        ph = pb[3] - pb[1]
        pw = pb[2] - pb[0]
        # 超过整屏阈值立即停止，防止框满整屏
        if pa > max_area or ph > max_h:
            break

        # 优先采用明显包裹了整张卡片或整条底栏的父容器
        best_box = pb
        if pw >= img_w * 0.80 and pa >= orig_area * 2.0:
            break
        cur = parent

    return best_box


def resolve_android_annotations(
    shot: dict[str, Any],
    xml_path: Path,
    img_w: int,
    img_h: int,
    shot_overrides: dict[str, list[int]],
) -> tuple[list[dict[str, Any]], list[str]]:
    nodes, parent_map = load_xml_nodes(xml_path)
    resolved: list[dict[str, Any]] = []
    missing: list[str] = []

    for ann in shot.get("annotations", []):
        idx = ann["index"]
        label = ann["label"]
        override_key = str(idx)

        if override_key in shot_overrides:
            ov = shot_overrides[override_key]
            box = clamp_box((int(ov[0]), int(ov[1]), int(ov[2]), int(ov[3])), img_w, img_h)
            resolved.append({"index": idx, "label": label, "box": box, "source": "override"})
            continue

        hits = match_xml_node(nodes, ann, img_w, img_h)
        if not hits:
            missing.append(f"[{shot['id']}] #{idx} {label}")
            resolved.append({"index": idx, "label": label, "box": None, "source": "missing"})
            continue

        node = hits[0]
        if ann.get("expand_to_parent"):
            # 若存在多个命中且同属一个未爆屏的卡片/栏，取最大合适容器
            box = smart_expand_parent(node, parent_map, img_w, img_h)
        else:
            raw_box = parse_bounds(node.attrib.get("bounds"))
            box = clamp_box(raw_box, img_w, img_h) if raw_box else None

        if box is None:
            missing.append(f"[{shot['id']}] #{idx} {label}")
            resolved.append({"index": idx, "label": label, "box": None, "source": "missing"})
        else:
            resolved.append({"index": idx, "label": label, "box": box, "source": "xml"})

    return resolved, missing


def resolve_web_annotations(
    shot: dict[str, Any],
    bounds_path: Path,
    img_w: int,
    img_h: int,
    shot_overrides: dict[str, list[int]],
) -> tuple[list[dict[str, Any]], list[str]]:
    data = json.loads(bounds_path.read_text(encoding="utf-8"))
    by_index = {int(a["index"]): a for a in data.get("annotations", [])}
    resolved: list[dict[str, Any]] = []
    missing: list[str] = []

    for ann in shot.get("annotations", []):
        idx = int(ann["index"])
        label = ann["label"]
        override_key = str(idx)

        if override_key in shot_overrides:
            ov = shot_overrides[override_key]
            box = clamp_box((int(ov[0]), int(ov[1]), int(ov[2]), int(ov[3])), img_w, img_h)
            resolved.append({"index": idx, "label": label, "box": box, "source": "override"})
            continue

        entry = by_index.get(idx)
        raw_box = entry.get("box") if entry else None
        if not raw_box or len(raw_box) != 4:
            missing.append(f"[{shot['id']}] #{idx} {label}")
            resolved.append({"index": idx, "label": label, "box": None, "source": "missing"})
            continue

        box = clamp_box(
            (int(raw_box[0]), int(raw_box[1]), int(raw_box[2]), int(raw_box[3])),
            img_w,
            img_h,
        )
        if box is None:
            missing.append(f"[{shot['id']}] #{idx} {label}")
            resolved.append({"index": idx, "label": label, "box": None, "source": "missing"})
        else:
            resolved.append({"index": idx, "label": label, "box": box, "source": "bounds"})

    return resolved, missing


def place_badge_center(
    box: tuple[int, int, int, int],
    radius: int,
    canvas_w: int,
    canvas_h: int,
    used_centers: list[tuple[int, int]],
) -> tuple[int, int]:
    """计算序号徽章圆心，自动避让画布边缘与已有徽章。"""
    x1, y1, x2, y2 = box
    margin = radius + 6

    # 优先贴合红框左上角外侧，再尝试右上角/左下角/框内左上角
    candidates = [
        (x1 - radius // 3, y1 - radius // 3),
        (x1 + radius // 2, y1 - radius // 2),
        (x1 - radius // 3, y1 + radius // 2),
        (x2 + radius // 3, y1 + radius // 2),
        (x1 + radius + 4, y1 + radius + 4),
    ]

    for cx, cy in candidates:
        cx = max(margin, min(canvas_w - margin, cx))
        cy = max(margin, min(canvas_h - margin, cy))
        if all(((cx - ux) ** 2 + (cy - uy) ** 2) >= (radius * 2.1) ** 2 for ux, uy in used_centers):
            used_centers.append((cx, cy))
            return (cx, cy)

    # 若全部靠近已有徽章，水平微移避让
    cx = max(margin, min(canvas_w - margin, x1 + radius // 2))
    cy = max(margin, min(canvas_h - margin, y1 + radius // 2))
    while any(((cx - ux) ** 2 + (cy - uy) ** 2) < (radius * 2.0) ** 2 for ux, uy in used_centers):
        cx = min(canvas_w - margin, cx + radius * 2)
        if cx >= canvas_w - margin:
            break
    used_centers.append((cx, cy))
    return (cx, cy)


def render_annotated_image(
    raw_png: Path,
    annotations: list[dict[str, Any]],
    style: dict[str, Any],
    max_width: int = 1080,
) -> Image.Image:
    """绘制高对比圆角框、序号徽章、圆角阴影与浅灰留白边框。"""
    img = Image.open(raw_png).convert("RGBA")
    padding = int(style.get("frame_padding", 24))
    frame_radius = int(style.get("frame_radius", 24))
    stroke = int(style.get("box_stroke_width", 5))
    box_radius = int(style.get("box_radius", 14))
    badge_radius = int(style.get("badge_radius", 20))
    hl_color = hex_to_rgba(style.get("highlight_color", "#D9483B"), 255)
    bg_color = (241, 244, 242, 255)  # 浅灰底（微含拾级绿调性）

    # 预缩放原图使最终成品宽度不超过 max_width（保证线宽和字号比例稳定）
    target_inner_w = max_width - padding * 2
    scale = 1.0
    if img.width > target_inner_w:
        scale = target_inner_w / img.width
        new_h = max(1, round(img.height * scale))
        img = img.resize((target_inner_w, new_h), Image.Resampling.LANCZOS)

    # 先给原图裁圆角并合成到带阴影的浅灰底画布上
    mask = Image.new("L", img.size, 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=frame_radius, fill=255)

    canvas_w = img.width + padding * 2
    canvas_h = img.height + padding * 2
    canvas = Image.new("RGBA", (canvas_w, canvas_h), bg_color)

    # 柔和投影
    shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        [padding, padding + 6, padding + img.width, padding + img.height + 6],
        radius=frame_radius,
        fill=(24, 38, 33, 38),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    canvas.alpha_composite(shadow)

    # 粘贴圆角原图与细边框
    canvas.paste(img, (padding, padding), mask)
    border_draw = ImageDraw.Draw(canvas)
    border_draw.rounded_rectangle(
        [padding, padding, padding + img.width - 1, padding + img.height - 1],
        radius=frame_radius,
        outline=(214, 222, 218, 255),
        width=2,
    )

    # 在画布坐标上绘制高亮框与序号徽章（徽章可稍微压在留白边缘，观感更好且不裁切）
    draw = ImageDraw.Draw(canvas)
    font = load_bold_font(int(badge_radius * 1.15))
    used_centers: list[tuple[int, int]] = []
    scaled_boxes: list[tuple[dict[str, Any], tuple[int, int, int, int]]] = []

    for ann in annotations:
        raw_box = ann.get("box")
        if not raw_box:
            continue
        x1 = int(round(raw_box[0] * scale)) + padding
        y1 = int(round(raw_box[1] * scale)) + padding
        x2 = int(round(raw_box[2] * scale)) + padding
        y2 = int(round(raw_box[3] * scale)) + padding
        # 稍微外扩 2px 让框线不压死文字
        x1 = max(padding - 2, x1 - 3)
        y1 = max(padding - 2, y1 - 3)
        x2 = min(padding + img.width + 2, x2 + 3)
        y2 = min(padding + img.height + 2, y2 + 3)
        scaled_boxes.append((ann, (x1, y1, x2, y2)))

    # 先画所有高亮框，再画所有徽章，保证徽章永远在最上层
    for _, (x1, y1, x2, y2) in scaled_boxes:
        # 轻微白色外描边提高在深色/彩色底上的辨识度
        draw.rounded_rectangle(
            [x1 - 2, y1 - 2, x2 + 2, y2 + 2],
            radius=box_radius + 2,
            outline=(255, 255, 255, 220),
            width=stroke + 2,
        )
        draw.rounded_rectangle(
            [x1, y1, x2, y2],
            radius=box_radius,
            outline=hl_color,
            width=stroke,
        )

    for ann, box in scaled_boxes:
        cx, cy = place_badge_center(box, badge_radius, canvas_w, canvas_h, used_centers)
        r = badge_radius
        # 徽章白边 + 实心红圆
        draw.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=(255, 255, 255, 255))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=hl_color)
        label_num = str(ann["index"])
        bbox = draw.textbbox((0, 0), label_num, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        tx = cx - tw / 2 - bbox[0]
        ty = cy - th / 2 - bbox[1]
        draw.text((tx, ty), label_num, font=font, fill=(255, 255, 255, 255))

    return canvas.convert("RGB")


def save_webp_under_limit(img: Image.Image, out_path: Path, max_kb: int = 150) -> tuple[float, tuple[int, int]]:
    """自适应调整 WebP 质量（必要时轻微降宽），确保体积 <= max_kb。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    qualities = [88, 84, 80, 76, 72, 68, 64, 58, 52, 46, 40, 34, 28]
    cur_img = img

    for _ in range(4):
        for q in qualities:
            cur_img.save(out_path, format="WEBP", quality=q, method=6)
            size_kb = out_path.stat().st_size / 1024
            if size_kb <= max_kb:
                return size_kb, cur_img.size
        # 最低质量仍超限时等比缩小 90% 再试
        next_w = max(600, int(cur_img.width * 0.9))
        if next_w >= cur_img.width:
            break
        next_h = max(1, round(cur_img.height * (next_w / cur_img.width)))
        cur_img = cur_img.resize((next_w, next_h), Image.Resampling.LANCZOS)

    return out_path.stat().st_size / 1024, cur_img.size


def extract_doc_captions(doc_rel: str, shot_id: str) -> list[str]:
    """从对应 Markdown 文档中提取该图片紧随其后的 ①②③④ 说明。"""
    doc_path = REPO_ROOT / doc_rel
    if not doc_path.is_file():
        return []
    lines = doc_path.read_text(encoding="utf-8").splitlines()
    target_idx = None
    for i, line in enumerate(lines):
        if f"/images/listen/{shot_id}.webp" in line:
            target_idx = i
            break
    if target_idx is None:
        return []

    captions: list[str] = []
    started = False
    for line in lines[target_idx + 1 :]:
        s = line.strip()
        if not s:
            if started:
                break
            continue
        if s.startswith("* ") and any(num in s for num in CIRCLED_NUMS):
            started = True
            captions.append(s[2:].strip())
        elif started and (line.startswith("  ") or line.startswith("\t")):
            continue
        elif started:
            break
    return captions


def format_caption_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


def write_preview_html(results: list[dict[str, Any]], max_kb: int, all_warnings: list[str]) -> None:
    ok_count = sum(1 for r in results if r["exists"] and r["size_kb"] <= max_kb and not r["missing"])
    total_count = len(results)

    warn_html = ""
    if all_warnings:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in all_warnings)
        warn_html = f'<div class="warn-box"><strong>待处理告警（{len(all_warnings)} 项）</strong><ul>{items}</ul></div>'

    cards_html = []
    for r in results:
        sid = html.escape(r["id"])
        title = html.escape(r["title"])
        doc_file = html.escape(r["doc_file"])
        platform = html.escape(r["platform"].upper())

        if r["exists"]:
            size_cls = "ok" if r["size_kb"] <= max_kb else "bad"
            meta = f'<span class="pill {size_cls}">{r["size_kb"]:.1f} KB / {max_kb} KB</span> <span class="pill">{r["dimensions"]}</span>'
            img_tag = f'<img src="../docs/public/images/listen/{sid}.webp" alt="{title}" onclick="openModal(this.src, \'{sid}\')" />'
        else:
            meta = '<span class="pill bad">未生成</span>'
            img_tag = '<div class="empty-img">尚未采集原图或渲染失败</div>'

        ann_rows = []
        for a in r.get("annotations", []):
            state_cls = "ok" if a.get("box") else "bad"
            src_label = a.get("source", "")
            ann_rows.append(
                f'<span class="chip {state_cls}">#{a["index"]} {html.escape(a["label"])} ({html.escape(src_label)})</span>'
            )
        chips_html = " ".join(ann_rows)

        caps = r.get("captions", [])
        if caps:
            cap_html = "<ul class=\"caps\">" + "".join(f"<li>{format_caption_html(c)}</li>" for c in caps) + "</ul>"
        else:
            cap_html = '<p class="muted">（未在文档中找到对应的 ①②③ 说明）</p>'

        cards_html.append(
            f"""
            <article class="card">
              <header>
                <div>
                  <span class="plat">{platform}</span>
                  <h3>{sid}</h3>
                  <div class="sub">{title} · <code>{doc_file}</code></div>
                </div>
                <div class="meta">{meta}</div>
              </header>
              <div class="img-wrap">{img_tag}</div>
              <div class="chips">{chips_html}</div>
              {cap_html}
            </article>
            """
        )

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>拾级文档截图验收页（{ok_count}/{total_count} 就绪）</title>
  <style>
    :root {{ --brand: #2D6A57; --danger: #D9483B; --bg: #f6f8f7; --card: #ffffff; --line: #e2e8e5; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 24px; font-family: "Microsoft YaHei", system-ui, sans-serif; background: var(--bg); color: #1f2926; }}
    .top {{ max-width: 1600px; margin: 0 auto 20px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
    .top h1 {{ margin: 0; font-size: 22px; color: var(--brand); }}
    .stats {{ font-size: 14px; color: #4c5b56; }}
    .warn-box {{ max-width: 1600px; margin: 0 auto 20px; padding: 14px 18px; border-radius: 12px; background: #fff3f2; border: 1px solid #f5c2bd; color: #8c231a; }}
    .warn-box ul {{ margin: 8px 0 0; padding-left: 20px; font-size: 13px; }}
    .grid {{ max-width: 1600px; margin: 0 auto; display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 18px; }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px; display: flex; flex-direction: column; gap: 10px; box-shadow: 0 2px 8px rgba(0,0,0,0.03); }}
    .card header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; }}
    .plat {{ display: inline-block; font-size: 11px; padding: 2px 6px; border-radius: 6px; background: rgba(45,106,87,0.12); color: var(--brand); font-weight: 700; margin-bottom: 4px; }}
    .card h3 {{ margin: 0; font-size: 15px; }}
    .sub {{ font-size: 12px; color: #5b6b66; margin-top: 2px; }}
    .meta {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .pill {{ font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #eef2f0; color: #394843; }}
    .pill.ok {{ background: #e3f3ed; color: #1f5c47; font-weight: 600; }}
    .pill.bad {{ background: #fde8e6; color: #b42318; font-weight: 600; }}
    .img-wrap img {{ width: 100%; height: auto; display: block; border-radius: 10px; cursor: zoom-in; border: 1px solid var(--line); }}
    .empty-img {{ height: 220px; border-radius: 10px; border: 1px dashed #c8d2ce; display: flex; align-items: center; justify-content: center; color: #7b8a85; font-size: 13px; background: #fafcfb; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .chip {{ font-size: 11px; padding: 2px 7px; border-radius: 6px; }}
    .chip.ok {{ background: #edf7f3; color: #225c48; }}
    .chip.bad {{ background: #fde8e6; color: #b42318; font-weight: 600; }}
    .caps {{ margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.65; color: #2e3b37; }}
    .muted {{ margin: 0; font-size: 12px; color: #7b8a85; }}
    code {{ background: #f1f4f2; padding: 1px 4px; border-radius: 4px; font-size: 11px; }}
    .modal {{ position: fixed; inset: 0; background: rgba(0,0,0,0.82); display: none; align-items: center; justify-content: center; padding: 24px; z-index: 99; cursor: zoom-out; }}
    .modal.show {{ display: flex; }}
    .modal img {{ max-width: 96vw; max-height: 94vh; border-radius: 12px; box-shadow: 0 10px 40px rgba(0,0,0,0.4); }}
  </style>
</head>
<body>
  <div class="top">
    <h1>拾级伴听 &amp; 远控文档截图验收页</h1>
    <div class="stats">完全就绪：<strong>{ok_count} / {total_count}</strong> · 点击任意图片可放大检查细节 · 体积上限 {max_kb} KB</div>
  </div>
  {warn_html}
  <div class="grid">{''.join(cards_html)}</div>
  <div class="modal" id="modal" onclick="this.classList.remove('show')">
    <img id="modalImg" src="" alt="" />
  </div>
  <script>
    function openModal(src, alt) {{
      const m = document.getElementById('modal');
      const img = document.getElementById('modalImg');
      img.src = src; img.alt = alt;
      m.classList.add('show');
    }}
  </script>
</body>
</html>
"""
    PREVIEW_HTML.write_text(page, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="截图标注、WebP 压缩与验收页生成")
    parser.add_argument("--only", type=str, default=None, help="仅重新渲染指定 shot id")
    parser.add_argument("--max-width", type=int, default=1080, help="成品最大宽度（px），默认 1080")
    args = parser.parse_args()

    if not SHOTS_JSON.is_file():
        sys.exit(f"[错误] 未找到配置文件：{SHOTS_JSON}")

    config = json.loads(SHOTS_JSON.read_text(encoding="utf-8"))
    style = config.get("style", {})
    max_kb = int(style.get("max_file_size_kb", 150))
    output_dir = REPO_ROOT / config.get("output_dir", "docs/public/images/listen")
    output_dir.mkdir(parents=True, exist_ok=True)

    overrides: dict[str, dict[str, list[int]]] = {}
    if OVERRIDES_JSON.is_file():
        overrides = json.loads(OVERRIDES_JSON.read_text(encoding="utf-8"))
        print(f"[配置] 已加载手动坐标微调：{OVERRIDES_JSON.name}")

    shots = config.get("shots", [])
    if args.only and not any(s["id"] == args.only for s in shots):
        sys.exit(f"[错误] 未找到 shot id：{args.only}")

    all_warnings: list[str] = []
    preview_items: list[dict[str, Any]] = []

    for shot in shots:
        sid = shot["id"]
        platform = shot.get("platform", "android")
        raw_png = RAW_DIR / f"{sid}.png"
        out_webp = output_dir / f"{sid}.webp"
        captions = extract_doc_captions(shot.get("doc_file", ""), sid)

        should_render = (args.only is None) or (args.only == sid)
        resolved_anns: list[dict[str, Any]] = []
        missing: list[str] = []
        exists = out_webp.is_file()
        size_kb = out_webp.stat().st_size / 1024 if exists else 0.0
        dims = ""

        if should_render:
            if not raw_png.is_file():
                msg = f"[{sid}] 缺少原图：{raw_png.name}"
                print(f"[警告] {msg}")
                all_warnings.append(msg)
            else:
                with Image.open(raw_png) as probe:
                    img_w, img_h = probe.size
                shot_ov = overrides.get(sid, {})

                if platform == "android":
                    xml_path = RAW_DIR / f"{sid}.xml"
                    if not xml_path.is_file():
                        msg = f"[{sid}] 缺少控件树：{xml_path.name}"
                        print(f"[警告] {msg}")
                        all_warnings.append(msg)
                        resolved_anns = [
                            {"index": a["index"], "label": a["label"], "box": None, "source": "no-xml"}
                            for a in shot.get("annotations", [])
                        ]
                    else:
                        resolved_anns, missing = resolve_android_annotations(
                            shot, xml_path, img_w, img_h, shot_ov
                        )
                else:
                    bounds_path = RAW_DIR / f"{sid}.bounds.json"
                    if not bounds_path.is_file():
                        msg = f"[{sid}] 缺少坐标文件：{bounds_path.name}"
                        print(f"[警告] {msg}")
                        all_warnings.append(msg)
                        resolved_anns = [
                            {"index": a["index"], "label": a["label"], "box": None, "source": "no-bounds"}
                            for a in shot.get("annotations", [])
                        ]
                    else:
                        resolved_anns, missing = resolve_web_annotations(
                            shot, bounds_path, img_w, img_h, shot_ov
                        )

                for m in missing:
                    print(f"[未命中] {m}")
                    all_warnings.append(f"标注未命中：{m}")

                rendered = render_annotated_image(raw_png, resolved_anns, style, max_width=args.max_width)
                size_kb, final_size = save_webp_under_limit(rendered, out_webp, max_kb=max_kb)
                dims = f"{final_size[0]}×{final_size[1]}"
                exists = True
                status = "OK" if size_kb <= max_kb else "超限"
                print(f"[{status}] {sid}.webp  {size_kb:.1f} KB  ({dims})")
        elif exists:
            with Image.open(out_webp) as cur:
                dims = f"{cur.width}×{cur.height}"

        preview_items.append(
            {
                "id": sid,
                "platform": platform,
                "title": shot.get("title", ""),
                "doc_file": shot.get("doc_file", ""),
                "exists": exists,
                "size_kb": size_kb,
                "dimensions": dims,
                "annotations": resolved_anns,
                "missing": missing,
                "captions": captions,
            }
        )

    write_preview_html(preview_items, max_kb=max_kb, all_warnings=all_warnings)
    print(f"\n[完成] 验收页已生成：{PREVIEW_HTML}")
    if all_warnings:
        print(f"[提示] 共发现 {len(all_warnings)} 项待处理告警，可在 preview.html 顶部查看或通过 scripts/overrides.json 微调坐标。")


if __name__ == "__main__":
    main()
