"""Spreadsheets, SQLite tables, and structured Data/Config converter engine."""
from __future__ import annotations

import configparser
import csv
import html as html_lib
import io
import json
import re
import sqlite3
import tomllib
import xml.dom.minidom
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import openpyxl
import tomli_w
import yaml
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from ..jobs import Job
from ..utils import safe_output_path


def _load_table(path: Path) -> tuple[list[str], list[list[Any]]]:
    ext = path.suffix.lower().lstrip(".")
    if ext == "xlsx":
        wb = openpyxl.load_workbook(str(path), data_only=True)
        try:
            ws = wb.active
            rows_raw = [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        if not rows_raw:
            return [], []
        headers = [str(c) if c is not None else f"col_{i + 1}" for i, c in enumerate(rows_raw[0])]
        rows = [["" if v is None else v for v in r] for r in rows_raw[1:]]
        return headers, rows

    if ext in ("csv", "tsv"):
        delim = "\t" if ext == "tsv" else ","
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(raw), delimiter=delim)
        all_rows = list(reader)
        if not all_rows:
            return [], []
        headers = [h if h else f"col_{i + 1}" for i, h in enumerate(all_rows[0])]
        return headers, all_rows[1:]

    if ext == "json":
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, list) and data and isinstance(data[0], dict):
            headers: list[str] = []
            seen: set[str] = set()
            for item in data:
                if isinstance(item, dict):
                    for k in item.keys():
                        ks = str(k)
                        if ks not in seen:
                            seen.add(ks)
                            headers.append(ks)
            rows = [[item.get(h, "") if isinstance(item, dict) else "" for h in headers] for item in data]
            return headers, rows
        if isinstance(data, list) and data and isinstance(data[0], list):
            headers = [str(x) for x in data[0]]
            return headers, data[1:]
        raise ValueError("JSON must be a list of objects (or list of rows) to convert as a table.")

    if ext in ("sqlite", "db"):
        conn = sqlite3.connect(str(path))
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
            tbl = cur.fetchone()
            if not tbl:
                raise ValueError("No tables found inside this SQLite database.")
            table_name = tbl[0].replace('"', '""')
            cur.execute(f'SELECT * FROM "{table_name}"')
            headers = [d[0] for d in cur.description]
            rows = [list(r) for r in cur.fetchall()]
            return headers, rows
        finally:
            conn.close()

    raise ValueError(f"Unsupported spreadsheet input format: .{ext}")


def _export_table(headers: list[str], rows: list[list[Any]], fmt: str, out_path: Path, stem: str) -> None:
    fmt = fmt.lower()
    str_rows = [["" if v is None else str(v) for v in r] for r in rows]

    if fmt in ("csv", "tsv"):
        delim = "\t" if fmt == "tsv" else ","
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=delim)
            writer.writerow(headers)
            writer.writerows(str_rows)
        return

    if fmt == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = (stem[:31] or "Sheet1")
        ws.append(headers)
        header_fill = PatternFill(start_color="3730A3", end_color="3730A3", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
        for row in rows:
            ws.append(list(row))
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(48, max(10, max_len + 3))
        wb.save(str(out_path))
        return

    if fmt == "json":
        records = [{h: (r[i] if i < len(r) else "") for i, h in enumerate(headers)} for r in rows]
        out_path.write_text(json.dumps(records, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        return

    if fmt == "md":
        h_line = "| " + " | ".join(h.replace("|", "\\|") for h in headers) + " |"
        sep = "| " + " | ".join("---" for _ in headers) + " |"
        body = ["| " + " | ".join((r[i] if i < len(r) else "").replace("|", "\\|") for i in range(len(headers))) + " |" for r in str_rows]
        out_path.write_text("\n".join([h_line, sep, *body]) + "\n", encoding="utf-8")
        return

    if fmt == "html":
        ths = "".join(f"<th>{html_lib.escape(h)}</th>" for h in headers)
        trs = []
        for r in str_rows:
            tds = "".join(f"<td>{html_lib.escape(r[i] if i < len(r) else '')}</td>" for i in range(len(headers)))
            trs.append(f"<tr>{tds}</tr>")
        doc = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html_lib.escape(stem)}</title>"
            "<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#1e293b;}table{border-collapse:collapse;width:100%;}"
            "th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left;}th{background:#3730a3;color:#fff;}"
            "tr:nth-child(even){background:#f8fafc;}</style></head><body>"
            f"<h2>{html_lib.escape(stem)}</h2><table><thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table></body></html>"
        )
        out_path.write_text(doc, encoding="utf-8")
        return

    if fmt == "pdf":
        styles = getSampleStyleSheet()
        cell_style = ParagraphStyle("TblCell", parent=styles["Normal"], fontSize=8.5, leading=11)
        hdr_style = ParagraphStyle("TblHdr", parent=styles["Normal"], fontSize=9, leading=11, textColor=colors.white)
        table_data = [[Paragraph(xml_escape(h), hdr_style) for h in headers]]
        for r in str_rows:
            table_data.append([Paragraph(xml_escape(r[i] if i < len(r) else ""), cell_style) for i in range(len(headers))])
        doc = SimpleDocTemplate(
            str(out_path),
            pagesize=landscape(letter),
            leftMargin=0.45 * inch,
            rightMargin=0.45 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch,
            title=stem,
        )
        tbl = Table(table_data, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3730a3")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        doc.build([tbl])
        return

    if fmt == "sqlite":
        safe_table = re.sub(r"[^a-zA-Z0-9_]", "_", stem).strip("_") or "data"
        if safe_table[0].isdigit():
            safe_table = f"t_{safe_table}"
        clean_cols: list[str] = []
        used: set[str] = set()
        for idx, h in enumerate(headers):
            col = re.sub(r"[^a-zA-Z0-9_]", "_", h).strip("_") or f"col_{idx + 1}"
            if col[0].isdigit():
                col = f"c_{col}"
            while col in used:
                col = f"{col}_"
            used.add(col)
            clean_cols.append(col)

        if out_path.exists():
            out_path.unlink()
        conn = sqlite3.connect(str(out_path))
        try:
            col_defs = ", ".join(f'"{c}" TEXT' for c in clean_cols)
            conn.execute(f'CREATE TABLE "{safe_table}" ({col_defs})')
            placeholders = ", ".join("?" for _ in clean_cols)
            norm_rows = [tuple((r[i] if i < len(r) else "") for i in range(len(clean_cols))) for r in str_rows]
            conn.executemany(f'INSERT INTO "{safe_table}" VALUES ({placeholders})', norm_rows)
            conn.commit()
        finally:
            conn.close()
        return

    raise ValueError(f"Unsupported spreadsheet target format: {fmt}")


def run_spreadsheet_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 spreadsheet, CSV, JSON, or SQLite file.")
    fmt = (job.options.get("format") or "xlsx").lower()
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        headers, rows = _load_table(Path(src))
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        _export_table(headers, rows, fmt, out_path, Path(src).stem)
        job.add_output(out_path, f"{len(rows)} row(s)")
    job.update(100, f"Converted {total} table(s) to {fmt.upper()}.")


def _xml_element_to_obj(el: ET.Element) -> Any:
    children = list(el)
    if not children and not el.attrib:
        return (el.text or "").strip()
    obj: dict[str, Any] = {}
    for k, v in el.attrib.items():
        obj[f"@{k}"] = v
    for child in children:
        val = _xml_element_to_obj(child)
        if child.tag in obj:
            if not isinstance(obj[child.tag], list):
                obj[child.tag] = [obj[child.tag]]
            obj[child.tag].append(val)
        else:
            obj[child.tag] = val
    if (el.text or "").strip() and obj:
        obj["#text"] = el.text.strip()
    return obj


def _obj_to_xml(tag: str, val: Any, parent: ET.Element | None = None) -> ET.Element:
    safe_tag = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(tag)) or "item"
    if safe_tag[0].isdigit():
        safe_tag = f"n_{safe_tag}"
    el = ET.Element(safe_tag) if parent is None else ET.SubElement(parent, safe_tag)
    if isinstance(val, dict):
        for k, v in val.items():
            if isinstance(v, list):
                for item in v:
                    _obj_to_xml(k, item, el)
            else:
                _obj_to_xml(k, v, el)
    elif isinstance(val, list):
        for item in val:
            _obj_to_xml("item", item, el)
    elif val is None:
        el.text = ""
    else:
        el.text = str(val)
    return el


def _sanitize_for_toml(val: Any) -> Any:
    if isinstance(val, dict):
        return {str(k): _sanitize_for_toml(v) for k, v in val.items() if v is not None}
    if isinstance(val, list):
        return [_sanitize_for_toml(v) for v in val if v is not None]
    if val is None:
        return ""
    return val


def run_data_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 data/config file.")
    fmt = (job.options.get("format") or "yaml").lower()
    pretty = bool(job.options.get("pretty", True))
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        p = Path(src)
        ext = p.suffix.lower().lstrip(".")
        raw = p.read_text(encoding="utf-8-sig", errors="replace")

        if ext == "json":
            data = json.loads(raw)
        elif ext in ("yaml", "yml"):
            data = yaml.safe_load(raw)
        elif ext == "toml":
            data = tomllib.loads(raw)
        elif ext == "xml":
            root = ET.fromstring(raw)
            data = {root.tag: _xml_element_to_obj(root)}
        elif ext == "ini":
            cp = configparser.ConfigParser()
            cp.read_string(raw)
            data = {sec: dict(cp.items(sec)) for sec in cp.sections()}
            if cp.defaults():
                data["DEFAULT"] = dict(cp.defaults())
        elif ext == "csv":
            reader = csv.DictReader(io.StringIO(raw))
            data = list(reader)
        else:
            raise ValueError(f"Unsupported data input format: .{ext}")

        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        if fmt == "json":
            out_text = json.dumps(data, indent=2 if pretty else None, ensure_ascii=False, default=str)
        elif fmt == "yaml":
            out_text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
        elif fmt == "toml":
            if not isinstance(data, dict):
                data = {"items": data}
            out_text = tomli_w.dumps(_sanitize_for_toml(data))
        elif fmt == "xml":
            if isinstance(data, dict) and len(data) == 1:
                root_key, root_val = next(iter(data.items()))
                root_el = _obj_to_xml(root_key, root_val)
            else:
                root_el = _obj_to_xml("root", data)
            xml_bytes = ET.tostring(root_el, encoding="utf-8")
            if pretty:
                out_text = xml.dom.minidom.parseString(xml_bytes).toprettyxml(indent="  ")
            else:
                out_text = xml_bytes.decode("utf-8")
        elif fmt == "ini":
            if not isinstance(data, dict):
                raise ValueError("INI requires a top-level object/dictionary.")
            cp = configparser.ConfigParser()
            for k, v in data.items():
                if isinstance(v, dict):
                    cp[str(k)] = {str(sk): "" if sv is None else str(sv) for sk, sv in v.items()}
                else:
                    if "DEFAULT" not in cp:
                        cp["DEFAULT"] = {}
                    cp["DEFAULT"][str(k)] = "" if v is None else str(v)
            buf = io.StringIO()
            cp.write(buf)
            out_text = buf.getvalue()
        elif fmt == "csv":
            if isinstance(data, list) and data and isinstance(data[0], dict):
                keys = list(dict.fromkeys(k for item in data if isinstance(item, dict) for k in item.keys()))
                buf = io.StringIO()
                writer = csv.DictWriter(buf, fieldnames=keys)
                writer.writeheader()
                writer.writerows(data)
                out_text = buf.getvalue()
            elif isinstance(data, dict):
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(["key", "value"])
                for k, v in data.items():
                    writer.writerow([k, json.dumps(v) if isinstance(v, (dict, list)) else v])
                out_text = buf.getvalue()
            else:
                raise ValueError("Data cannot be flattened cleanly to CSV.")
        else:
            raise ValueError(f"Unsupported data target format: {fmt}")

        out_path.write_text(out_text, encoding="utf-8")
        job.add_output(out_path)
    job.update(100, f"Converted {total} data file(s) to {fmt.upper()}.")
