#!/usr/bin/env python3
"""Build the Chinese research paper PDF from PAPER.md and existing vector figures.

Dependencies: reportlab, pymupdf. Chinese font: system WenQuanYi Zen Hei TTC.
Run from any directory: python reports/paper/build_paper.py
"""
from __future__ import annotations

import argparse
import html
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SOURCE = HERE / "PAPER.md"
FIGURES = ROOT / "reports" / "performance_audit" / "figures"
PAGE_W, PAGE_H = A4
MARGIN = 36
WIDTH = PAGE_W - 2 * MARGIN
TOP = PAGE_H - 61
BOTTOM = 48
NAVY = colors.HexColor("#12324A")
TEAL = colors.HexColor("#007F82")
INK = colors.HexColor("#203544")
MUTED = colors.HexColor("#526778")
LIGHT = colors.HexColor("#EFF5F7")
RULE = colors.HexColor("#D9E3E8")
ORANGE = colors.HexColor("#A84F13")
WHITE = colors.white

FONT = "WQY"
FONT_BOLD = "WQYBold"
LATIN = "LiberationSans"
LATIN_BOLD = "LiberationSansBold"
MONO = "DejaVuMono"
MATH = "DejaVuSans"

TABLE_WIDTHS = {
    (2, 0): [70, 350, 103.28],
    (2, 1): [108, 202, 213.28],
    (3, 0): [108, 210, 205.28],
    (4, 0): [102, 170, 251.28],
    (4, 1): [102, 190, 231.28],
    (6, 0): [115, 172, 236.28],
    (6, 1): [105, 185, 233.28],
    (7, 0): [115, 190, 218.28],
    (8, 0): [100, 210, 213.28],
    (9, 0): [100, 200, 223.28],
    (10, 0): [125, 75, 65, 85, 173.28],
    (11, 0): [65, 105, 45, 65, 65, 60, 118.28],
    (12, 0): [65, 55, 90, 90, 90, 133.28],
    (12, 1): [65, 145, 145, 168.28],
    (13, 0): [50, 236, 237.28],
    (15, 0): [130, 130, 60, 135, 68.28],
    (16, 0): [135, 75, 90, 223.28],
    (17, 0): [140, 95, 95, 95, 98.28],
    (18, 0): [150, 125, 125, 123.28],
    (19, 0): [140, 125, 85, 85, 88.28],
    (20, 0): [105, 125, 293.28],
    (22, 0): [110, 185, 228.28],
    (23, 0): [110, 255, 158.28],
    (24, 0): [35, 190, 298.28],
}

FIGURE_MAX = {5: 275, 10: 350, 11: 325, 13: 365, 14: 365, 15: 340, 16: 355, 17: 340, 18: 345, 19: 340}


def register_fonts() -> None:
    wqy = Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
    if not wqy.exists():
        raise FileNotFoundError("WenQuanYi Zen Hei TTC not found: /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
    pdfmetrics.registerFont(TTFont(FONT, str(wqy), subfontIndex=0))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(wqy), subfontIndex=0))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT, boldItalic=FONT_BOLD)
    for name, path in (
        (LATIN, "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        (LATIN_BOLD, "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        (MONO, "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        (MATH, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ):
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(name, path))
    pdfmetrics.registerFontFamily(LATIN, normal=LATIN, bold=LATIN_BOLD, italic=LATIN, boldItalic=LATIN_BOLD)


def inline(text: str, *, reference: bool = False) -> str:
    """Small Markdown-to-ReportLab inline converter; links are preserved."""
    if not text:
        return ""
    text = text.replace("•", "·")
    text = html.escape(text, quote=False)
    # Local Markdown links are labels in PDF; section 8 lists their actual paths.
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<link href="{m.group(2)}" color="#007F82">{m.group(1)}</link>' if m.group(2).startswith(("http://", "https://")) else f'<font color="#007F82">{m.group(1)}</font>', text)
    text = re.sub(r"`([^`]+)`", lambda m: f'<font name="{MONO}" size="8.0">{m.group(1)}</font>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
    # Link bare external URLs, preserving the displayed text.
    text = re.sub(r"(?<![\"=])https?://[^\s<]+", lambda m: f'<link href="{m.group(0)}" color="#007F82">{m.group(0)}</link>', text)
    # WenQuanYi lacks several mathematical/subscript/accented glyphs. Use DejaVu
    # only for those glyphs, preserving Unicode in the PDF text layer.
    text = re.sub(r"([ćŷᵢ⁻ₐₘₙ−][ćŷᵢ⁻ₐₘₙ−¹²³]*)", lambda m: f'<font name="{MATH}">{m.group(1)}</font>', text)
    return text


@dataclass
class Block:
    kind: str
    text: str = ""
    rows: list[list[str]] | None = None
    figure: str = ""
    title: str = ""
    caption: str = ""
    table_index: int = 0


def parse_page(text: str) -> list[Block]:
    lines = text.strip().splitlines()
    blocks: list[Block] = []
    i = 0
    table_index = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        if not line or line == "<!-- END -->":
            i += 1
            continue
        if line.startswith("{{FIGURE:"):
            match = re.match(r"\{\{FIGURE:([^|]+)\|([^|]+)\|(.+)\}\}", line)
            if not match:
                raise ValueError(f"Invalid figure marker: {line}")
            blocks.append(Block("figure", figure=match.group(1), title=match.group(2), caption=match.group(3)))
            i += 1
            continue
        if line.startswith("!["):
            match = re.match(r"!\[([^\]]+)\]\(([^)]+)\)", line)
            if not match:
                raise ValueError(f"Invalid Markdown figure: {line}")
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            caption = ""
            if i < len(lines) and lines[i].strip().startswith("*") and lines[i].strip().endswith("*"):
                caption = lines[i].strip().strip("*")
                i += 1
            blocks.append(Block("figure", figure=Path(match.group(2)).stem, title=match.group(1), caption=caption))
            continue
        if line.startswith("#"):
            m = re.match(r"(#{1,3})\s+(.*)", line)
            if m:
                blocks.append(Block("h" + str(len(m.group(1))), text=m.group(2)))
                i += 1
                continue
        if line.startswith(">"):
            blocks.append(Block("callout", text=line[1:].strip()))
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in row):
                    rows.append(row)
                i += 1
            blocks.append(Block("table", rows=rows, table_index=table_index))
            table_index += 1
            continue
        if line.startswith("- "):
            blocks.append(Block("bullet", text=line[2:].strip()))
            i += 1
            continue
        if re.match(r"\d+\.\s", line):
            blocks.append(Block("number", text=line))
            i += 1
            continue
        # Join wrapped prose lines until a blank or structural marker.
        parts = [line]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", ">", "|", "- ", "{{", "![")) or re.match(r"\d+\.\s", nxt):
                break
            parts.append(nxt)
            i += 1
        blocks.append(Block("p", text=" ".join(parts)))
    return blocks


def styles(scale: float = 1.0, page: int = 1):
    base = 11.0 * scale
    leading = 16.0 * scale
    table_size = (8.8 if page == 24 else 9.0) * scale
    table_lead = (11.5 if page == 24 else 12.2) * scale
    return {
        "title": ParagraphStyle("title", fontName=FONT, fontSize=24 * scale, leading=31 * scale, textColor=NAVY, spaceAfter=8),
        "subtitle": ParagraphStyle("subtitle", fontName=FONT, fontSize=14.2 * scale, leading=20 * scale, textColor=TEAL, spaceAfter=8),
        "english": ParagraphStyle("english", fontName=LATIN, fontSize=11.2 * scale, leading=15 * scale, textColor=MUTED, spaceAfter=9),
        "meta": ParagraphStyle("meta", fontName=FONT, fontSize=8.6 * scale, leading=12 * scale, textColor=MUTED, spaceAfter=10),
        "h1": ParagraphStyle("h1", fontName=FONT, fontSize=19 * scale, leading=25 * scale, textColor=NAVY, spaceAfter=11),
        "h2": ParagraphStyle("h2", fontName=FONT, fontSize=13.5 * scale, leading=18.5 * scale, textColor=TEAL, spaceBefore=5, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName=FONT, fontSize=11.8 * scale, leading=16 * scale, textColor=NAVY, spaceBefore=4, spaceAfter=5),
        "body": ParagraphStyle("body", fontName=FONT, fontSize=base, leading=leading, textColor=INK, spaceAfter=7 * scale, wordWrap="CJK", splitLongWords=True),
        "bullet": ParagraphStyle("bullet", fontName=FONT, fontSize=base, leading=leading, textColor=INK, leftIndent=12, spaceAfter=4 * scale, wordWrap="CJK", splitLongWords=True),
        "callout": ParagraphStyle("callout", fontName=FONT, fontSize=10.3 * scale, leading=15 * scale, textColor=NAVY, leftIndent=10, rightIndent=8, spaceAfter=7 * scale, wordWrap="CJK", splitLongWords=True),
        "table": ParagraphStyle("table", fontName=FONT, fontSize=table_size, leading=table_lead, textColor=INK, wordWrap="CJK", splitLongWords=True),
        "table_header": ParagraphStyle("table_header", fontName=FONT, fontSize=table_size, leading=table_lead, textColor=WHITE, wordWrap="CJK", splitLongWords=True),
        "caption": ParagraphStyle("caption", fontName=FONT, fontSize=8.7 * scale, leading=11.8 * scale, textColor=MUTED, spaceAfter=5 * scale, wordWrap="CJK", splitLongWords=True),
        "reference": ParagraphStyle("reference", fontName=FONT, fontSize=9.0 * scale, leading=12.2 * scale, textColor=INK, spaceAfter=4 * scale, wordWrap="CJK", splitLongWords=True),
    }


def paragraph(text: str, style: ParagraphStyle, *, reference: bool = False) -> Paragraph:
    return Paragraph(inline(text, reference=reference), style)


def figure_info(name: str) -> tuple[float, float]:
    source = FIGURES / f"{name}.pdf"
    if not source.exists():
        raise FileNotFoundError(source)
    doc = pymupdf.open(source)
    rect = doc[0].rect
    dims = (float(rect.width), float(rect.height))
    doc.close()
    return dims


def table_widths(page: int, index: int, ncols: int) -> list[float]:
    result = TABLE_WIDTHS.get((page, index))
    if result:
        if len(result) != ncols:
            raise ValueError(f"Width spec for page {page} table {index}: {len(result)} vs {ncols}")
        total = sum(result)
        return [x * WIDTH / total for x in result]
    return [WIDTH / ncols] * ncols


def make_flowables(blocks: list[Block], page: int, scale: float):
    ss = styles(scale, page)
    flowables = []
    for block in blocks:
        if block.kind == "h1":
            if page == 1:
                title_text = inline(block.text).replace("迁移适配与风险约束", "迁移适配<br/>与风险约束")
                flowables.append(("title", Paragraph(title_text, ss["title"]), 8 * scale))
            else:
                flowables.append(("h1", paragraph(block.text, ss["h1"]), 11 * scale))
        elif block.kind == "h2":
            flowables.append(("subtitle" if page == 1 else "h2", paragraph(block.text, ss["subtitle"] if page == 1 else ss["h2"]), 7 * scale))
        elif block.kind == "h3":
            flowables.append(("h3", paragraph(block.text, ss["h3"]), 5 * scale))
        elif block.kind == "p":
            if page == 1 and block.text.startswith("**英文题目"):
                # English subtitle gets a dedicated Latin font for clean rendering.
                clean = block.text.replace("**英文题目｜", "").replace("**", "")
                flowables.append(("english", Paragraph(html.escape(clean), ss["english"]), 8 * scale))
            elif page == 1 and block.text.startswith("**研究报告"):
                flowables.append(("meta", paragraph(block.text, ss["meta"]), 8 * scale))
            elif page == 24 and re.match(r"\[\d+\]", block.text):
                flowables.append(("reference", paragraph(block.text, ss["reference"], reference=True), 4 * scale))
            else:
                flowables.append(("p", paragraph(block.text, ss["body"]), 7 * scale))
        elif block.kind == "bullet":
            flowables.append(("bullet", paragraph(block.text, ss["bullet"]), 4 * scale))
        elif block.kind == "number":
            flowables.append(("number", paragraph(block.text, ss["body"]), 5 * scale))
        elif block.kind == "callout":
            flowables.append(("callout", paragraph(block.text, ss["callout"]), 9 * scale))
        elif block.kind == "table":
            rows = block.rows or []
            widths = table_widths(page, block.table_index, len(rows[0]))
            data = []
            for r_i, row in enumerate(rows):
                cells = []
                for c_i, val in enumerate(row):
                    if page == 2 and block.table_index == 0 and r_i > 0 and c_i == 2:
                        m = re.match(r"(\d+)", val)
                        if m:
                            val = f'<link href="#paper_page_{m.group(1)}" color="#007F82">{val}</link>'
                            cells.append(Paragraph(val, ss["table"]))
                            continue
                    cells.append(paragraph(val, ss["table_header"] if r_i == 0 else ss["table"]))
                data.append(cells)
            t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
            cmds = [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4 * scale),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4 * scale),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, NAVY),
                ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
            ]
            for r_i in range(1, len(data)):
                if r_i % 2 == 1:
                    cmds.append(("BACKGROUND", (0, r_i), (-1, r_i), LIGHT))
            t.setStyle(TableStyle(cmds))
            flowables.append(("table", t, 8 * scale))
        elif block.kind == "figure":
            fw, fh = figure_info(block.figure)
            max_h = FIGURE_MAX.get(page, 355)
            factor = min(WIDTH / fw, max_h / fh)
            w, h = fw * factor, fh * factor
            title = paragraph(block.title, ss["caption"])
            caption = paragraph(block.caption, ss["caption"])
            flowables.append(("figure", (block.figure, w, h, title, caption), 8 * scale))
    return flowables


def measure(flowables) -> float:
    total = 0.0
    for kind, obj, gap in flowables:
        if kind == "figure":
            _, w, h, title, caption = obj
            total += h + title.wrap(WIDTH, 500)[1] + caption.wrap(WIDTH, 500)[1] + 5
        elif kind == "callout":
            total += obj.wrap(WIDTH - 20, 1000)[1] + 14
        elif kind == "bullet":
            total += obj.wrap(WIDTH - 12, 1000)[1]
        else:
            total += obj.wrap(WIDTH, 1000)[1]
        total += gap
    return total


def draw_page(c: canvas.Canvas, page: int, total_pages: int, blocks: list[Block], scale: float, flowables, figures: list[dict]) -> None:
    c.setPageSize(A4)
    c.setFillColor(WHITE)
    c.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    c.bookmarkPage(f"paper_page_{page}")
    heading = next((b.text for b in blocks if b.kind == "h1"), "封面与摘要")
    level = 1 if re.match(r"^\d+(?:\.\d+)+", heading) else 0
    c.addOutlineEntry(heading, f"paper_page_{page}", level=level, closed=False)

    c.setFillColor(NAVY)
    c.setFont(LATIN_BOLD, 8.4)
    c.drawString(MARGIN, PAGE_H - 29, "AGENTIC SOFT SENSING  /  RESEARCH REPORT")
    c.setFont(FONT, 8)
    c.setFillColor(MUTED)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 29, "原稿 v1.0 对照 · 证据型研究报告")
    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(MARGIN, PAGE_H - 39, PAGE_W - MARGIN, PAGE_H - 39)

    y = TOP
    for kind, obj, gap in flowables:
        if kind == "figure":
            name, w, h, title, caption = obj
            x = MARGIN + (WIDTH - w) / 2
            y -= h
            c.setStrokeColor(RULE)
            c.setLineWidth(0.5)
            c.rect(x, y, w, h, fill=0, stroke=1)
            figures.append({"page": page - 1, "name": name, "x": x, "y": y, "w": w, "h": h})
            y -= 5
            for p in (title, caption):
                _, ph = p.wrap(WIDTH, 500)
                p.drawOn(c, MARGIN, y - ph)
                y -= ph
        elif kind == "callout":
            _, ph = obj.wrap(WIDTH - 20, 1000)
            box_h = ph + 14
            c.setFillColor(LIGHT)
            c.rect(MARGIN, y - box_h, WIDTH, box_h, fill=1, stroke=0)
            c.setFillColor(TEAL)
            c.rect(MARGIN, y - box_h, 3, box_h, fill=1, stroke=0)
            obj.drawOn(c, MARGIN + 8, y - ph - 7)
            y -= box_h
        elif kind == "bullet":
            _, ph = obj.wrap(WIDTH - 12, 1000)
            c.setFillColor(TEAL)
            c.circle(MARGIN + 3, y - 6.2 * scale, 1.6 * scale, fill=1, stroke=0)
            obj.drawOn(c, MARGIN, y - ph)
            y -= ph
        else:
            _, ph = obj.wrap(WIDTH, 1000)
            if kind in ("h1", "h2", "h3", "title", "subtitle"):
                c.saveState()
                c.setStrokeColor(NAVY if kind in ("h1", "title", "h3") else TEAL)
                c.setLineWidth(0.12 if kind in ("h1", "title") else 0.08)
                c._code.append("BT 2 Tr ET")
                obj.drawOn(c, MARGIN, y - ph)
                c._code.append("BT 0 Tr ET")
                c.restoreState()
            else:
                obj.drawOn(c, MARGIN, y - ph)
            y -= ph
        y -= gap

    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(MARGIN, 38, PAGE_W - MARGIN, 38)
    c.setFillColor(MUTED)
    c.setFont(FONT, 8)
    c.drawString(MARGIN, 24, "证据型研究报告 · 非投稿版本 · 历史报告保留")
    c.setFont(LATIN, 8)
    c.drawRightString(PAGE_W - MARGIN, 24, f"{page:02d} / {total_pages:02d}")
    c.showPage()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "AGENTIC_SOFT_SENSING_PAPER.pdf")
    args = parser.parse_args()
    register_fonts()
    raw = SOURCE.read_text(encoding="utf-8")
    pages = [parse_page(p) for p in raw.split("<!-- PAGE -->")]
    if len(pages) != 24:
        raise ValueError(f"Expected 24 explicit pages, got {len(pages)}")
    layouts = []
    for idx, blocks in enumerate(pages, 1):
        chosen = None
        for scale in [1.0, 0.98, 0.96, 0.94, 0.92, 0.90, 0.88, 0.86, 0.84]:
            flow = make_flowables(blocks, idx, scale)
            height = measure(flow)
            if height <= TOP - BOTTOM:
                chosen = (scale, flow, height)
                break
        if chosen is None:
            chosen = (0.84, flow, height)
        layouts.append(chosen)

    with tempfile.TemporaryDirectory(prefix="agentic-paper-") as td:
        temp = Path(td) / "base.pdf"
        c = canvas.Canvas(str(temp), pagesize=A4, pageCompression=1, invariant=1)
        c.setTitle("Agentic Soft Sensing：能力画像、迁移适配与风险约束的工业软测量体系")
        c.setCreator("Agentic Soft Sensing research report builder")
        c.setAuthor("项目研究报告（作者/单位未提供）")
        c.setSubject("原稿 v1.0 对照；高炉单资产；研发过程、实验结果与证据边界")
        c.setKeywords("Agentic Soft Sensing, capability profile, transfer, missingness, lifecycle, high furnace")
        figures: list[dict] = []
        for idx, (blocks, layout) in enumerate(zip(pages, layouts), 1):
            scale, flow, _ = layout
            draw_page(c, idx, len(pages), blocks, scale, flow, figures)
        c.save()

        doc = pymupdf.open(temp)
        for f in figures:
            source = pymupdf.open(FIGURES / f"{f['name']}.pdf")
            rect = pymupdf.Rect(f["x"], PAGE_H - f["y"] - f["h"], f["x"] + f["w"], PAGE_H - f["y"])
            doc[f["page"]].show_pdf_page(rect, source, 0, keep_proportion=True, overlay=True)
            source.close()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        meta = doc.metadata
        meta.update({"creationDate": "D:20261214000000+08'00'", "modDate": "D:20261214000000+08'00'", "creator": "Agentic Soft Sensing research report builder", "producer": "ReportLab / PyMuPDF"})
        doc.set_metadata(meta)
        doc.save(args.output, garbage=4, deflate=True)
        doc.close()

    layout_report = []
    for idx, (scale, _, height) in enumerate(layouts, 1):
        layout_report.append({"page": idx, "scale": scale, "content_height": round(height, 2), "available": round(TOP - BOTTOM, 2), "overflow": round(max(0, height - (TOP - BOTTOM)), 2)})
    (HERE / "layout_audit.json").write_text(json.dumps(layout_report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PDF: {args.output}")
    print(f"Pages: {len(pages)}; figures: {len(figures)}")
    for row in layout_report:
        print(f"p{row['page']:02d}: scale={row['scale']:.2f} height={row['content_height']:.1f}/{row['available']:.1f} overflow={row['overflow']:.1f}")


if __name__ == "__main__":
    main()
