"""Document & eBook converter engine: DOCX, PPTX, Markdown, HTML, RTF, TXT, PDF, and EPUB."""
from __future__ import annotations

import html as html_lib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import markdown as md_lib
import pymupdf as fitz
from bs4 import BeautifulSoup
from docx import Document
from ebooklib import epub
from pptx import Presentation
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..jobs import Job
from ..utils import safe_output_path


@dataclass
class DocBlock:
    kind: str  # "heading" | "paragraph" | "list_item" | "code" | "table"
    text: str = ""
    level: int = 1
    rows: list[list[str]] | None = None


def _strip_rtf(raw: str) -> str:
    """Extract clean plain text from an RTF document."""
    text = re.sub(r"\\par[d]?\b", "\n", raw)
    text = re.sub(r"\\line\b", "\n", text)
    text = re.sub(r"\\tab\b", "\t", text)
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", errors="replace"), text)
    text = re.sub(r"\{\\\*[^}]*\}", "", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("{", "").replace("}", "")
    lines = [ln.rstrip() for ln in text.splitlines()]
    return "\n".join(lines).strip()


def _blocks_from_html(raw_html: str) -> list[DocBlock]:
    soup = BeautifulSoup(raw_html, "html.parser")
    for bad in soup(["script", "style"]):
        bad.decompose()

    blocks: list[DocBlock] = []
    root = soup.body or soup
    for el in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "table"], recursive=True):
        # Skip elements already inside a table cell or list item we'll visit directly
        if el.name == "p" and el.find_parent(["li", "td", "th"]):
            continue
        if el.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            txt = el.get_text(" ", strip=True)
            if txt:
                blocks.append(DocBlock(kind="heading", text=txt, level=int(el.name[1])))
        elif el.name == "p":
            txt = el.get_text(" ", strip=True)
            if txt:
                blocks.append(DocBlock(kind="paragraph", text=txt))
        elif el.name == "li":
            txt = el.get_text(" ", strip=True)
            if txt:
                blocks.append(DocBlock(kind="list_item", text=txt))
        elif el.name == "pre":
            txt = el.get_text("\n", strip=False).strip("\n")
            if txt:
                blocks.append(DocBlock(kind="code", text=txt))
        elif el.name == "table":
            rows: list[list[str]] = []
            for tr in el.find_all("tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                if cells:
                    rows.append(cells)
            if rows:
                blocks.append(DocBlock(kind="table", rows=rows))

    if not blocks:
        fallback = root.get_text("\n", strip=True)
        for para in fallback.split("\n\n"):
            p = para.strip()
            if p:
                blocks.append(DocBlock(kind="paragraph", text=p))
    return blocks


def _blocks_from_docx(path: Path) -> list[DocBlock]:
    doc = Document(str(path))
    blocks: list[DocBlock] = []
    # Preserve order of paragraphs and tables via body children
    para_map = {p._element: p for p in doc.paragraphs}
    table_map = {t._element: t for t in doc.tables}

    for child in doc.element.body:
        if child in para_map:
            p = para_map[child]
            txt = p.text.strip()
            if not txt:
                continue
            style_name = (p.style.name or "").lower() if p.style else ""
            if style_name.startswith("heading"):
                lvl = 1
                m = re.search(r"(\d+)", style_name)
                if m:
                    lvl = min(6, max(1, int(m.group(1))))
                blocks.append(DocBlock(kind="heading", text=txt, level=lvl))
            elif "list" in style_name or "bullet" in style_name:
                blocks.append(DocBlock(kind="list_item", text=txt))
            else:
                blocks.append(DocBlock(kind="paragraph", text=txt))
        elif child in table_map:
            tbl = table_map[child]
            rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            if rows:
                blocks.append(DocBlock(kind="table", rows=rows))
    return blocks


def _blocks_from_pptx(path: Path) -> list[DocBlock]:
    prs = Presentation(str(path))
    blocks: list[DocBlock] = []
    for idx, slide in enumerate(prs.slides, start=1):
        title_txt = slide.shapes.title.text.strip() if slide.shapes.title and slide.shapes.title.text else ""
        blocks.append(DocBlock(kind="heading", text=title_txt or f"Slide {idx}", level=2))
        for shape in slide.shapes:
            if shape == slide.shapes.title:
                continue
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    txt = para.text.strip()
                    if txt:
                        kind = "list_item" if para.level > 0 or len(shape.text_frame.paragraphs) > 1 else "paragraph"
                        blocks.append(DocBlock(kind=kind, text=txt))
            elif shape.has_table:
                rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                if rows:
                    blocks.append(DocBlock(kind="table", rows=rows))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                blocks.append(DocBlock(kind="paragraph", text=f"Speaker notes: {notes}"))
    return blocks


def _blocks_from_pdf(path: Path) -> list[DocBlock]:
    blocks: list[DocBlock] = []
    with fitz.open(str(path)) as doc:
        if doc.is_encrypted:
            raise ValueError(f"'{path.name}' is password-protected. Unlock it in PDF Studio first.")
        for idx, page in enumerate(doc, start=1):
            blocks.append(DocBlock(kind="heading", text=f"Page {idx}", level=2))
            txt = page.get_text("text").strip()
            for para in re.split(r"\n\s*\n", txt):
                cleaned = " ".join(para.splitlines()).strip()
                if cleaned:
                    blocks.append(DocBlock(kind="paragraph", text=cleaned))
    return blocks


def _blocks_from_epub(path: Path) -> tuple[str, list[DocBlock]]:
    book = epub.read_epub(str(path))
    title = path.stem
    titles = book.get_metadata("DC", "title")
    if titles and titles[0][0]:
        title = str(titles[0][0])

    blocks: list[DocBlock] = [DocBlock(kind="heading", text=title, level=1)]
    items_by_id = {item.get_id(): item for item in book.get_items()}

    ordered_items: list[Any] = []
    seen_ids: set[str] = set()
    for sp_id, _ in book.spine:
        item = items_by_id.get(sp_id)
        if item is not None:
            ordered_items.append(item)
            seen_ids.add(sp_id)
    for item in book.get_items():
        if item.get_id() not in seen_ids and getattr(item, "media_type", "") in ("application/xhtml+xml", "text/html"):
            ordered_items.append(item)

    for item in ordered_items:
        content = item.get_content()
        if isinstance(content, bytes):
            raw = content.decode("utf-8", errors="replace")
        else:
            raw = str(content)
        blocks.extend(_blocks_from_html(raw))
    return title, blocks


def _read_blocks(path: Path) -> tuple[str, list[DocBlock]]:
    ext = path.suffix.lower().lstrip(".")
    title = path.stem
    if ext == "docx":
        return title, _blocks_from_docx(path)
    if ext == "pptx":
        return title, _blocks_from_pptx(path)
    if ext == "pdf":
        return title, _blocks_from_pdf(path)
    if ext == "epub":
        return _blocks_from_epub(path)
    if ext in ("html", "htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        return title, _blocks_from_html(raw)
    if ext in ("md", "markdown"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        rendered = md_lib.markdown(raw, extensions=["tables", "fenced_code"])
        return title, _blocks_from_html(rendered)
    if ext == "rtf":
        raw = _strip_rtf(path.read_text(encoding="utf-8", errors="replace"))
    else:
        raw = path.read_text(encoding="utf-8", errors="replace")

    blocks: list[DocBlock] = []
    for para in re.split(r"\r?\n\s*\r?\n", raw.strip()):
        lines = [ln.rstrip() for ln in para.splitlines() if ln.strip()]
        if lines:
            blocks.append(DocBlock(kind="paragraph", text=" ".join(lines)))
    return title, blocks


def _write_blocks_txt(blocks: list[DocBlock], out_path: Path) -> None:
    parts: list[str] = []
    for b in blocks:
        if b.kind == "heading":
            parts.append(b.text.upper() if b.level == 1 else b.text)
        elif b.kind == "list_item":
            parts.append(f"• {b.text}")
        elif b.kind == "table" and b.rows:
            parts.append("\n".join("\t".join(r) for r in b.rows))
        else:
            parts.append(b.text)
    out_path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")


def _write_blocks_md(blocks: list[DocBlock], out_path: Path) -> None:
    parts: list[str] = []
    for b in blocks:
        if b.kind == "heading":
            parts.append(f"{'#' * max(1, min(6, b.level))} {b.text}")
        elif b.kind == "list_item":
            parts.append(f"- {b.text}")
        elif b.kind == "code":
            parts.append(f"```\n{b.text}\n```")
        elif b.kind == "table" and b.rows:
            cols = max(len(r) for r in b.rows)
            norm = [r + [""] * (cols - len(r)) for r in b.rows]
            header = "| " + " | ".join(c.replace("|", "\\|") for c in norm[0]) + " |"
            sep = "| " + " | ".join("---" for _ in range(cols)) + " |"
            body = ["| " + " | ".join(c.replace("|", "\\|") for c in row) + " |" for row in norm[1:]]
            parts.append("\n".join([header, sep, *body]))
        else:
            parts.append(b.text)
    out_path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")


def _blocks_to_html_body(blocks: list[DocBlock]) -> str:
    parts: list[str] = []
    in_list = False
    for b in blocks:
        if b.kind == "list_item":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"  <li>{html_lib.escape(b.text)}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False

        if b.kind == "heading":
            lvl = max(1, min(6, b.level))
            parts.append(f"<h{lvl}>{html_lib.escape(b.text)}</h{lvl}>")
        elif b.kind == "code":
            parts.append(f"<pre><code>{html_lib.escape(b.text)}</code></pre>")
        elif b.kind == "table" and b.rows:
            rows_html = ["<table>"]
            for ri, row in enumerate(b.rows):
                tag = "th" if ri == 0 else "td"
                cells = "".join(f"<{tag}>{html_lib.escape(c)}</{tag}>" for c in row)
                rows_html.append(f"<tr>{cells}</tr>")
            rows_html.append("</table>")
            parts.append("\n".join(rows_html))
        else:
            parts.append(f"<p>{html_lib.escape(b.text)}</p>")
    if in_list:
        parts.append("</ul>")
    return "\n".join(parts)


def _write_blocks_html(title: str, blocks: list[DocBlock], out_path: Path) -> None:
    body = _blocks_to_html_body(blocks)
    doc = (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset='utf-8'>\n"
        f"<title>{html_lib.escape(title)}</title>\n"
        "<style>"
        "body{font-family:'Segoe UI',system-ui,sans-serif;max-width:860px;margin:2.5rem auto;padding:0 1.25rem;color:#1e293b;line-height:1.65;}"
        "h1,h2,h3{color:#0f172a;margin-top:1.5em;} table{border-collapse:collapse;width:100%;margin:1.25rem 0;}"
        "th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left;} th{background:#f1f5f9;}"
        "pre{background:#0f172a;color:#e2e8f0;padding:1rem;border-radius:8px;overflow:auto;}"
        "</style>\n</head>\n<body>\n"
        f"{body}\n</body>\n</html>\n"
    )
    out_path.write_text(doc, encoding="utf-8")


def _write_blocks_docx(blocks: list[DocBlock], out_path: Path) -> None:
    doc = Document()
    for b in blocks:
        if b.kind == "heading":
            doc.add_heading(b.text, level=max(0, min(9, b.level)))
        elif b.kind == "list_item":
            doc.add_paragraph(b.text, style="List Bullet")
        elif b.kind == "table" and b.rows:
            cols = max(len(r) for r in b.rows)
            tbl = doc.add_table(rows=len(b.rows), cols=cols)
            tbl.style = "Table Grid"
            for ri, row in enumerate(b.rows):
                for ci in range(cols):
                    tbl.cell(ri, ci).text = row[ci] if ci < len(row) else ""
        else:
            doc.add_paragraph(b.text)
    doc.save(str(out_path))


def _write_blocks_pdf(title: str, blocks: list[DocBlock], out_path: Path) -> None:
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle("OmniBody", parent=styles["Normal"], fontSize=10.5, leading=15, spaceAfter=6)
    code_style = ParagraphStyle("OmniCode", parent=styles["Code"], fontSize=9, leading=12, backColor=colors.HexColor("#f1f5f9"))
    heading_styles = {
        1: ParagraphStyle("OmniH1", parent=styles["Heading1"], fontSize=18, leading=22, spaceAfter=8, spaceBefore=10),
        2: ParagraphStyle("OmniH2", parent=styles["Heading2"], fontSize=14, leading=18, spaceAfter=6, spaceBefore=8),
        3: ParagraphStyle("OmniH3", parent=styles["Heading3"], fontSize=12, leading=15, spaceAfter=4, spaceBefore=6),
    }

    story: list[Any] = []
    for b in blocks:
        if b.kind == "heading":
            st = heading_styles.get(min(3, max(1, b.level)), heading_styles[3])
            story.append(Paragraph(xml_escape(b.text), st))
        elif b.kind == "list_item":
            story.append(Paragraph(f"• {xml_escape(b.text)}", body_style))
        elif b.kind == "code":
            safe_code = xml_escape(b.text).replace("\n", "<br/>")
            story.append(Paragraph(safe_code, code_style))
            story.append(Spacer(1, 6))
        elif b.kind == "table" and b.rows:
            cols = max(len(r) for r in b.rows)
            norm = [[Paragraph(xml_escape(r[ci] if ci < len(r) else ""), body_style) for ci in range(cols)] for r in b.rows]
            tbl = Table(norm, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(tbl)
            story.append(Spacer(1, 8))
        else:
            story.append(Paragraph(xml_escape(b.text), body_style))

    if not story:
        story.append(Paragraph(xml_escape(title), body_style))

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=title,
    )
    doc.build(story)


def _write_blocks_epub(title: str, blocks: list[DocBlock], out_path: Path) -> None:
    book = epub.EpubBook()
    book.set_identifier(f"omniconvert-{uuid.uuid4().hex}")
    book.set_title(title)
    book.set_language("en")

    # Split into chapters at level-1/2 headings when available
    chapters_blocks: list[tuple[str, list[DocBlock]]] = []
    cur_title = title
    cur_list: list[DocBlock] = []
    for b in blocks:
        if b.kind == "heading" and b.level <= 2 and cur_list:
            chapters_blocks.append((cur_title, cur_list))
            cur_title = b.text
            cur_list = [b]
        else:
            cur_list.append(b)
    if cur_list or not chapters_blocks:
        chapters_blocks.append((cur_title, cur_list))

    css = epub.EpubItem(
        uid="style_default",
        file_name="style/default.css",
        media_type="text/css",
        content="body{font-family:serif;line-height:1.6;margin:1.2em;} h1,h2,h3{font-family:sans-serif;}",
    )
    book.add_item(css)

    epub_chapters: list[epub.EpubHtml] = []
    for idx, (ch_title, ch_blocks) in enumerate(chapters_blocks, start=1):
        ch = epub.EpubHtml(title=ch_title, file_name=f"chap_{idx}.xhtml", lang="en")
        ch.content = f"<html><head><title>{html_lib.escape(ch_title)}</title></head><body>{_blocks_to_html_body(ch_blocks)}</body></html>"
        ch.add_item(css)
        book.add_item(ch)
        epub_chapters.append(ch)

    book.toc = tuple(epub_chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *epub_chapters]
    epub.write_epub(str(out_path), book)


def _export_blocks(title: str, blocks: list[DocBlock], fmt: str, out_path: Path) -> None:
    fmt = fmt.lower()
    if fmt == "pdf":
        _write_blocks_pdf(title, blocks, out_path)
    elif fmt == "docx":
        _write_blocks_docx(blocks, out_path)
    elif fmt == "html":
        _write_blocks_html(title, blocks, out_path)
    elif fmt == "md":
        _write_blocks_md(blocks, out_path)
    elif fmt == "txt":
        _write_blocks_txt(blocks, out_path)
    elif fmt == "epub":
        _write_blocks_epub(title, blocks, out_path)
    else:
        raise ValueError(f"Unsupported document target format: {fmt}")


def run_doc_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 document file.")
    fmt = (job.options.get("format") or "pdf").lower()
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        title, blocks = _read_blocks(Path(src))
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        _export_blocks(title, blocks, fmt, out_path)
        job.add_output(out_path)
    job.update(100, f"Converted {total} document(s) to {fmt.upper()}.")


def run_ebook_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 eBook or document file.")
    fmt = (job.options.get("format") or "epub").lower()
    custom_title = (job.options.get("book_title") or "").strip()
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        title, blocks = _read_blocks(Path(src))
        if custom_title:
            title = custom_title
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        _export_blocks(title, blocks, fmt, out_path)
        job.add_output(out_path)
    job.update(100, f"Converted {total} eBook(s) to {fmt.upper()}.")
