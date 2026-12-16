#!/usr/bin/env python3
"""
Informe SEO completo en varios formatos.

build_report() ordena los resultados del análisis en un informe (portada con
la puntuación, resumen por análisis, problemas prioritarios, detalle,
recomendaciones y palabras clave) y save_report() lo escribe en:

  pdf   con Qt (QTextDocument + QPdfWriter), sin dependencias externas
  html  página autónoma, lista para abrir o enviar
  docx  documento de Word (python-docx; viene con Katphi Office)
  xlsx  libro de Excel con una hoja por sección (openpyxl)
  md    Markdown
  json  informe estructurado + resultados completos
  csv   tabla de problemas
"""

from seo_analyzer_i18n import tr
import csv
import html
import json
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

REPORT_FORMATS = {
    "pdf": ("PDF", tr("Documento PDF (*.pdf)")),
    "docx": ("Word", tr("Documento de Word (*.docx)")),
    "html": ("HTML", tr("Página web (*.html)")),
    "xlsx": ("Excel", tr("Libro de Excel (*.xlsx)")),
    "md": ("Markdown", "Markdown (*.md)"),
    "json": ("JSON", "JSON (*.json)"),
    "csv": ("CSV", "CSV (*.csv)"),
}

_DEFAULT_NAMES = {
    "meta": "Meta Tags", "heading": tr("Estructura de Headings"), "image": tr("Optimización de Imágenes"),
    "link": tr("Enlaces"), "performance": tr("Rendimiento"), "schema": "Schema Markup",
    "accessibility": tr("Accesibilidad"),
}
_TYPE_LABEL = {"error": tr("Crítico"), "warning": tr("Aviso"), "info": "Info"}
_TYPE_ORDER = {"error": 0, "warning": 1, "info": 2}
_COLORS = {"good": "#1a7f37", "warn": "#9a6700", "bad": "#cf222e", "muted": "#57606a",
           "accent": "#0969da", "border": "#d0d7de", "head": "#f6f8fa"}


def score_level(score) -> str:
    try:
        score = float(score)
    except (TypeError, ValueError):
        return "bad"
    return "good" if score >= 80 else "warn" if score >= 50 else "bad"


def _level_text(level: str) -> str:
    return {"good": tr("Bueno"), "warn": tr("Mejorable"), "bad": tr("Deficiente")}[level]


def build_report(results: Dict[str, Any], url: str, keywords: Optional[list] = None,
                 analyzer_names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Estructura común a todos los formatos."""
    names = dict(_DEFAULT_NAMES)
    names.update(analyzer_names or {})
    sections, issues_all, recs = [], [], []
    for key, res in results.items():
        if key == "overall" or not isinstance(res, dict):
            continue
        name = names.get(key, key.replace("_", " ").title())
        issues = sorted(res.get("issues") or [], key=lambda i: _TYPE_ORDER.get(i.get("type"), 3))
        section_recs = [r for r in res.get("recommendations") or [] if r]
        sections.append({"key": key, "name": name, "score": res.get("score", 0),
                         "level": score_level(res.get("score", 0)),
                         "issues": [{"type": i.get("type", "info"), "message": i.get("message", ""),
                                     "element": str(i.get("element", "") or "")} for i in issues],
                         "recommendations": section_recs})
        for i in issues:
            issues_all.append({"section": name, "type": i.get("type", "info"),
                               "message": i.get("message", ""), "element": str(i.get("element", "") or "")})
        for r in section_recs:
            if r not in recs:
                recs.append(r)
    counts = {t: sum(1 for i in issues_all if i["type"] == t) for t in ("error", "warning", "info")}
    overall = results.get("overall", {}).get("score")
    if overall is None:
        overall = round(sum(s["score"] for s in sections) / len(sections)) if sections else 0
    # Problemas críticos y avisos, con los repetidos agrupados ("Imagen sin alt (×6)")
    grouped = {}
    for i in issues_all:
        if i["type"] in ("error", "warning"):
            key = (i["type"], i["section"], i["message"])
            grouped[key] = grouped.get(key, 0) + 1
    priorities = [{"type": t, "section": sec, "count": n,
                   "message": msg if n == 1 else f"{msg} (×{n})"}
                  for (t, sec, msg), n in sorted(grouped.items(), key=lambda kv: _TYPE_ORDER.get(kv[0][0], 3))][:15]
    kws = [{"keyword": k.get("keyword", ""), "type": k.get("type", ""), "count": k.get("count", 0),
            "density": k.get("density", 0), "in_key_tags": bool(k.get("in_key_tags"))}
           for k in (keywords or [])]
    return {
        "title": tr("Informe SEO"),
        "url": url,
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "overall": overall,
        "overall_level": score_level(overall),
        "counts": counts,
        "sections": sections,
        "priorities": priorities,
        "recommendations": recs,
        "keywords": kws,
        "generator": "Katphi SEO Analyzer",
    }


# ── HTML (también es la base del PDF) ─────────────────────────────────────

def _e(text) -> str:
    return html.escape(str(text if text is not None else ""))


def to_html(report: Dict[str, Any], for_print: bool = False) -> str:
    """HTML autónomo. Con for_print=True usa solo el CSS que entiende QTextDocument."""
    c = _COLORS
    lvl = report["overall_level"]
    rows = []

    def table(headers, body_rows, widths=None):
        out = [f'<table width="100%" cellspacing="0" cellpadding="5" border="1" '
               f'style="border-collapse:collapse; border-color:{c["border"]}; margin:6px 0 14px 0">']
        cells = []
        for i, h in enumerate(headers):
            width = ' width="%s"' % widths[i] if widths else ""
            cells.append(f'<th align="left"{width} style="background-color:{c["head"]}">{_e(h)}</th>')
        out.append("<tr>" + "".join(cells) + "</tr>")
        for r in body_rows:
            out.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in r) + "</tr>")
        out.append("</table>")
        return "".join(out)

    def badge(level, text):
        return f'<span style="color:{c[level]}; font-weight:bold">{_e(text)}</span>'

    def type_badge(t):
        level = {"error": "bad", "warning": "warn"}.get(t, "muted")
        return badge(level, _TYPE_LABEL.get(t, t))

    rows.append(f'<h1 style="color:{c["accent"]}">{_e(report["title"])}</h1>')
    rows.append(tr("<p><b>URL:</b> <a href=\"{value}\">{value}</a><br><b>Fecha:</b> {value2}<br><b>Generado por:</b> {value3}</p>", value=_e(report["url"]), value2=_e(report["date"]), value3=_e(report["generator"])))
    counts = report["counts"]
    rows.append(tr("<p style=\"font-size:16pt\">Puntuación global: {value} <span style=\"color:{value2}\">({value3})</span></p>", value=badge(lvl, str(report["overall"]) + "/100"), value2=c[lvl], value3=_level_text(lvl)))
    rows.append(f'<p>{badge("bad", str(counts["error"]) + " críticos")} &nbsp; '
                f'{badge("warn", str(counts["warning"]) + " avisos")} &nbsp; '
                f'{badge("muted", str(counts["info"]) + " informativos")}</p>')

    rows.append(tr("<h2>Resumen por análisis</h2>"))
    rows.append(table([tr("Análisis"), tr("Puntuación"), tr("Estado"), tr("Problemas")],
                      [[_e(s["name"]), badge(s["level"], f'{s["score"]}/100'), _e(_level_text(s["level"])),
                        _e(len(s["issues"]))] for s in report["sections"]],
                      ["40%", "20%", "20%", "20%"]))

    if report["priorities"]:
        rows.append(tr("<h2>Problemas prioritarios</h2>"))
        rows.append(table([tr("Tipo"), tr("Análisis"), tr("Problema")],
                          [[type_badge(i["type"]), _e(i["section"]), _e(i["message"])]
                           for i in report["priorities"]], ["14%", "26%", "60%"]))

    if report["recommendations"]:
        rows.append("<h2>Recomendaciones</h2><ol>")
        rows += [f"<li>{_e(r)}</li>" for r in report["recommendations"]]
        rows.append("</ol>")

    rows.append(tr("<h2>Detalle por análisis</h2>"))
    for s in report["sections"]:
        rows.append(f'<h3>{_e(s["name"])} — {badge(s["level"], str(s["score"]) + "/100")}</h3>')
        if s["issues"]:
            rows.append(table([tr("Tipo"), tr("Problema"), tr("Elemento")],
                              [[type_badge(i["type"]), _e(i["message"]), _e(i["element"][:120])]
                               for i in s["issues"]], ["14%", "56%", "30%"]))
        else:
            rows.append(tr("<p>Sin problemas detectados.</p>"))
        if s["recommendations"]:
            rows.append("<ul>" + "".join(f"<li>{_e(r)}</li>" for r in s["recommendations"]) + "</ul>")

    if report["keywords"]:
        rows.append(tr("<h2>Palabras clave</h2>"))
        rows.append(table([tr("Palabra clave"), tr("Tipo"), "Apariciones", tr("Densidad"), tr("En título/H1/description")],
                          [[_e(k["keyword"]), _e(k["type"]), _e(k["count"]), _e(f'{k["density"]} %'),
                            tr("Sí") if k["in_key_tags"] else "No"] for k in report["keywords"][:40]]))

    body = "\n".join(rows)
    if for_print:
        return f'<html><body style="font-size:10pt">{body}</body></html>'
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(report["title"])} — {_e(report["url"])}</title>
<style>
body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #1f2328; max-width: 980px;
       margin: 32px auto; padding: 0 16px; line-height: 1.5; }}
table {{ border-collapse: collapse; }} th, td {{ border: 1px solid {c["border"]}; vertical-align: top; }}
a {{ color: {c["accent"]}; word-break: break-all; }} h2 {{ border-bottom: 1px solid {c["border"]}; padding-bottom: 4px; }}
@media print {{ body {{ margin: 0; }} }}
</style></head><body>
{body}
</body></html>"""


def _write_pdf(report: Dict[str, Any], path: str) -> None:
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
    writer.setTitle(f'{report["title"]} — {report["url"]}')
    writer.setCreator(report["generator"])
    doc = QTextDocument()
    font = QFont()
    font.setPointSize(10)
    doc.setDefaultFont(font)
    doc.setHtml(to_html(report, for_print=True))
    doc.print_(writer)
    del writer   # cierra y escribe el archivo
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise OSError(tr("No se pudo escribir el PDF"))


# ── Otros formatos ────────────────────────────────────────────────────────

def to_markdown(report: Dict[str, Any]) -> str:
    def cell(t):
        return str(t).replace("|", "\\|").replace("\n", " ")

    out = [f'# {report["title"]}', "", f'- **URL:** {report["url"]}', tr("- **Fecha:** {value}", value=report["date"]),
           tr("- **Puntuación global:** {value}/100 ({value2})", value=report["overall"], value2=_level_text(report["overall_level"])),
           tr("- **Problemas:** {value} críticos, {value2} avisos, {value3} informativos", value=report["counts"]["error"], value2=report["counts"]["warning"], value3=report["counts"]["info"]), "", tr("## Resumen por análisis"), "",
           tr("| Análisis | Puntuación | Estado | Problemas |"), "|---|---|---|---|"]
    out += [f'| {cell(s["name"])} | {s["score"]}/100 | {_level_text(s["level"])} | {len(s["issues"])} |'
            for s in report["sections"]]
    if report["priorities"]:
        out += ["", tr("## Problemas prioritarios"), "", tr("| Tipo | Análisis | Problema |"), "|---|---|---|"]
        out += [f'| {_TYPE_LABEL.get(i["type"], i["type"])} | {cell(i["section"])} | {cell(i["message"])} |'
                for i in report["priorities"]]
    if report["recommendations"]:
        out += ["", "## Recomendaciones", ""] + [f"{n}. {r}" for n, r in enumerate(report["recommendations"], 1)]
    out += ["", tr("## Detalle por análisis")]
    for s in report["sections"]:
        out += ["", f'### {s["name"]} — {s["score"]}/100', ""]
        out += [f'- **{_TYPE_LABEL.get(i["type"], i["type"])}:** {i["message"]}'
                + (f' (`{i["element"][:80]}`)' if i["element"] else "") for i in s["issues"]] \
            or [tr("Sin problemas detectados.")]
    if report["keywords"]:
        out += ["", tr("## Palabras clave"), "", tr("| Palabra clave | Tipo | Apariciones | Densidad | En título/H1/description |"),
                "|---|---|---|---|---|"]
        out += [f'| {cell(k["keyword"])} | {k["type"]} | {k["count"]} | {k["density"]} % | '
                f'{"Sí" if k["in_key_tags"] else "No"} |' for k in report["keywords"][:40]]
    out += ["", f'_{report["generator"]}_', ""]
    return "\n".join(out)


def _import_docx():
    """python-docx viaja con el visor de Katphi Office (office_viewer/_vendor)."""
    try:
        import docx  # noqa: F401
        return docx
    except ImportError:
        pass
    try:
        from plugin_paths import find_plugin_dir
        viewer = find_plugin_dir("office_viewer")
        vendor = os.path.join(str(viewer), "_vendor") if viewer else ""
        if vendor and os.path.isdir(vendor) and vendor not in sys.path:
            sys.path.append(vendor)
        import docx  # noqa: F401
        return docx
    except Exception:
        raise RuntimeError(tr("La exportación a Word necesita Katphi 3.6 o posterior (visor de Office)"))


def _write_docx(report: Dict[str, Any], path: str) -> None:
    docx = _import_docx()
    from docx.shared import Pt, RGBColor

    document = docx.Document()
    document.styles["Normal"].font.size = Pt(10)
    document.core_properties.title = f'{report["title"]} — {report["url"]}'
    document.core_properties.author = report["generator"]
    colors = {k: RGBColor.from_string(v.lstrip("#").upper()) for k, v in _COLORS.items()}

    def add_table(headers, body_rows):
        t = document.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        for i, h in enumerate(headers):
            t.rows[0].cells[i].text = ""
            t.rows[0].cells[i].paragraphs[0].add_run(str(h)).bold = True
        for r in body_rows:
            cells = t.add_row().cells
            for i, value in enumerate(r):
                if isinstance(value, tuple):
                    run = cells[i].paragraphs[0].add_run(str(value[0]))
                    run.font.color.rgb = colors[value[1]]
                    run.bold = True
                else:
                    cells[i].text = str(value)
        document.add_paragraph()

    def type_cell(t):
        return (_TYPE_LABEL.get(t, t), {"error": "bad", "warning": "warn"}.get(t, "muted"))

    document.add_heading(report["title"], 0)
    p = document.add_paragraph()
    p.add_run("URL: ").bold = True
    p.add_run(report["url"])
    p = document.add_paragraph()
    p.add_run(tr("Fecha: ")).bold = True
    p.add_run(report["date"])
    p = document.add_paragraph()
    p.add_run(tr("Puntuación global: ")).bold = True
    run = p.add_run(f'{report["overall"]}/100 ({_level_text(report["overall_level"])})')
    run.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = colors[report["overall_level"]]
    counts = report["counts"]
    document.add_paragraph(tr("{value} críticos · {value2} avisos · {value3} informativos", value=counts["error"], value2=counts["warning"], value3=counts["info"]))

    document.add_heading(tr("Resumen por análisis"), 1)
    add_table([tr("Análisis"), tr("Puntuación"), tr("Estado"), tr("Problemas")],
              [[s["name"], (f'{s["score"]}/100', s["level"]), _level_text(s["level"]), len(s["issues"])]
               for s in report["sections"]])
    if report["priorities"]:
        document.add_heading(tr("Problemas prioritarios"), 1)
        add_table([tr("Tipo"), tr("Análisis"), tr("Problema")],
                  [[type_cell(i["type"]), i["section"], i["message"]] for i in report["priorities"]])
    if report["recommendations"]:
        document.add_heading("Recomendaciones", 1)
        for r in report["recommendations"]:
            document.add_paragraph(r, style="List Number")
    document.add_heading(tr("Detalle por análisis"), 1)
    for s in report["sections"]:
        document.add_heading(f'{s["name"]} — {s["score"]}/100', 2)
        if s["issues"]:
            add_table([tr("Tipo"), tr("Problema"), tr("Elemento")],
                      [[type_cell(i["type"]), i["message"], i["element"][:120]] for i in s["issues"]])
        else:
            document.add_paragraph(tr("Sin problemas detectados."))
    if report["keywords"]:
        document.add_heading(tr("Palabras clave"), 1)
        add_table([tr("Palabra clave"), tr("Tipo"), "Apariciones", tr("Densidad"), tr("En título/H1/description")],
                  [[k["keyword"], k["type"], k["count"], f'{k["density"]} %', tr("Sí") if k["in_key_tags"] else "No"]
                   for k in report["keywords"][:40]])
    document.save(path)


def _write_xlsx(report: Dict[str, Any], path: str) -> None:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    fills = {k: Font(bold=True, color=v.lstrip("#").upper()) for k, v in _COLORS.items()}

    def sheet(name, header, rows, level_col=None):
        ws = wb.create_sheet(name)
        ws.append(header)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=_COLORS["head"].lstrip("#").upper())
        for r in rows:
            ws.append(r)
        if level_col is not None:
            for row in ws.iter_rows(min_row=2):
                level = row[level_col].value
                if level in (tr("Crítico"), tr("Deficiente")):
                    row[level_col].font = fills["bad"]
                elif level in (tr("Aviso"), tr("Mejorable")):
                    row[level_col].font = fills["warn"]
                elif level == tr("Bueno"):
                    row[level_col].font = fills["good"]
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = ws.dimensions
        for col in range(1, len(header) + 1):
            width = max((len(str(ws.cell(row=r, column=col).value or "")) for r in range(1, min(ws.max_row, 200) + 1)),
                        default=8)
            ws.column_dimensions[get_column_letter(col)].width = min(width + 2, 70)
        return ws

    ws = sheet(tr("Resumen"), [tr("Análisis"), tr("Puntuación"), tr("Estado"), tr("Problemas")],
               [[s["name"], s["score"], _level_text(s["level"]), len(s["issues"])] for s in report["sections"]]
               + [["Global", report["overall"], _level_text(report["overall_level"]),
                   sum(len(s["issues"]) for s in report["sections"])]], level_col=2)
    ws.append([])
    ws.append(["URL", report["url"]])
    ws.append([tr("Fecha"), report["date"]])
    sheet(tr("Problemas"), [tr("Análisis"), tr("Tipo"), tr("Problema"), tr("Elemento")],
          [[s["name"], _TYPE_LABEL.get(i["type"], i["type"]), i["message"], i["element"][:300]]
           for s in report["sections"] for i in s["issues"]], level_col=1)
    sheet("Recomendaciones", ["#", tr("Recomendación")],
          [[n, r] for n, r in enumerate(report["recommendations"], 1)])
    if report["keywords"]:
        sheet(tr("Palabras clave"), [tr("Palabra clave"), tr("Tipo"), "Apariciones", tr("Densidad %"), tr("En título/H1/description")],
              [[k["keyword"], k["type"], k["count"], k["density"], tr("Sí") if k["in_key_tags"] else "No"]
               for k in report["keywords"]])
    wb.save(path)


def _write_csv(report: Dict[str, Any], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["url", "fecha", "analisis", "puntuacion", "tipo", "problema", "elemento"])
        for s in report["sections"]:
            if not s["issues"]:
                w.writerow([report["url"], report["date"], s["name"], s["score"], "", "", ""])
            for i in s["issues"]:
                w.writerow([report["url"], report["date"], s["name"], s["score"],
                            _TYPE_LABEL.get(i["type"], i["type"]), i["message"], i["element"]])


def save_report(report: Dict[str, Any], fmt: str, path: str, raw_results: Optional[dict] = None) -> str:
    """Escribe el informe en `path` con el formato `fmt`. Devuelve la ruta."""
    fmt = (fmt or "").lower()
    if fmt not in REPORT_FORMATS:
        raise ValueError(f"Formato no soportado: {fmt}")
    ext = "." + fmt
    if not path.lower().endswith(ext):
        path += ext
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    if fmt == "pdf":
        _write_pdf(report, path)
    elif fmt == "html":
        with open(path, "w", encoding="utf-8") as f:
            f.write(to_html(report))
    elif fmt == "md":
        with open(path, "w", encoding="utf-8") as f:
            f.write(to_markdown(report))
    elif fmt == "docx":
        _write_docx(report, path)
    elif fmt == "xlsx":
        _write_xlsx(report, path)
    elif fmt == "csv":
        _write_csv(report, path)
    elif fmt == "json":
        data = dict(report)
        if raw_results is not None:
            data["raw_results"] = raw_results
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
    return path


def default_filename(url: str, fmt: str) -> str:
    from urllib.parse import urlparse
    host = urlparse(url).netloc or "pagina"
    host = "".join(ch if ch.isalnum() or ch in "-." else "_" for ch in host)[:60]
    return tr("informe_seo_{host}_{value:%Y%m%d_%H%M}.{fmt}", host=host, value=datetime.now(), fmt=fmt)
