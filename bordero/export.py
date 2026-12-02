"""Salvataggio della lista: Excel, CSV, PDF e testo."""
import csv
import datetime
import os

from .text import fmt_duration, join_names

COLUMNS = ["N.", "Titolo", "Compositori", "Autori del testo", "Artista / interprete", "Durata",
           "Album", "ISWC", "Fonte autori", "Note", "File"]

FORMATS = [("Excel (.xlsx)", ".xlsx"), ("CSV per Excel/fogli (.csv)", ".csv"),
           ("PDF (.pdf)", ".pdf"), ("Testo (.txt)", ".txt")]


def table(rows):
    out = []
    for i, r in enumerate(rows, 1):
        out.append([i, r.title, join_names(r.composers), join_names(r.lyricists), r.artist,
                    fmt_duration(r.duration), r.album, r.iswc, r.source,
                    r.note, os.path.basename(r.path)])
    return out


def save(rows, path, title="Elenco brani per il programma musicale"):
    """Salva nel formato indicato dall'estensione del file."""
    ext = os.path.splitext(path)[1].lower()
    data = table(rows)
    if ext == ".xlsx":
        _xlsx(data, path, title)
    elif ext == ".csv":
        _csv(data, path)
    elif ext == ".pdf":
        _pdf(data, path, title)
    elif ext == ".txt":
        _txt(data, path, title)
    else:
        raise ValueError(f"formato non previsto: {ext}")
    return path


def _csv(data, path):
    # punto e virgola e BOM: Excel in italiano lo apre già diviso in colonne
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUMNS)
        w.writerows(data)


def _xlsx(data, path, title):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Brani"
    ws.append(COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2B5797")
        c.alignment = Alignment(vertical="center")
    for row in data:
        ws.append(row)
    widths = [5, 36, 32, 28, 26, 8, 28, 16, 13, 30, 40]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    info = wb.create_sheet("Info")
    info.append([title])
    info.append(["Creato il", datetime.datetime.now().strftime("%d/%m/%Y %H:%M")])
    info.append(["Brani", len(data)])
    info.append(["Autori da verificare sul repertorio SIAE prima della consegna."])
    wb.save(path)


def _pdf(data, path, title):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=8, leading=10)
    head = ParagraphStyle("h", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    cols = [0, 1, 2, 3, 4, 5]          # N., Titolo, Compositori, Autori testo, Artista, Durata

    def P(t, st=cell):
        t = str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return Paragraph(t, st)
    rows = [[P(COLUMNS[c], head) for c in cols]] + [[P(r[c]) for c in cols] for r in data]
    doc = SimpleDocTemplate(path, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=title)
    w = [10 * mm, 70 * mm, 62 * mm, 52 * mm, 56 * mm, 16 * mm]
    t = Table(rows, colWidths=w, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2B5797")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0F3F8")]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B0B8C8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story = [Paragraph(title, ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=13)),
             Paragraph(f"{len(data)} brani · {datetime.datetime.now():%d/%m/%Y}",
                       ParagraphStyle("s", fontName="Helvetica", fontSize=9, textColor=colors.grey)),
             Spacer(1, 5 * mm), t]
    doc.build(story)


def _txt(data, path, title):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{title}\n{len(data)} brani · {datetime.datetime.now():%d/%m/%Y}\n\n")
        for r in data:
            f.write(f"{r[0]}. {r[1]}  ({r[5]})\n")
            if r[2]:
                f.write(f"    Compositori: {r[2]}\n")
            if r[3]:
                f.write(f"    Autori del testo: {r[3]}\n")
            if r[4]:
                f.write(f"    Artista: {r[4]}\n")
            f.write("\n")
