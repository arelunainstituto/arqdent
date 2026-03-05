"""
pdf_generator.py — Gerador de PDF profissional para relatórios ArqDent.

Funcionalidades:
- Parser de Markdown em secções (título + conteúdo)
- Cada secção é mantida inteira numa página (sem quebras no meio da categoria)
- Colunas proporcionais ao conteúdo com mínimos garantidos
- Zebra-stripe, cabeçalhos repetidos, estilo Caderno de Encargos
"""

import os
import re
import tempfile
from typing import List, Tuple, Dict, Any

from fpdf import FPDF
from fpdf.enums import Align


# ── Constantes ────────────────────────────────────────────────────

PAGE_W    = 210
MARGIN    = 12
USABLE_W  = PAGE_W - 2 * MARGIN       # ~186 mm
ROW_H     = 5.5                         # altura base linha de texto
MIN_COL_W = 10.0                        # mínimo absoluto fpdf2
HEADER_H  = 14                          # altura cabeçalho de página
FOOTER_H  = 14                          # altura rodapé
H_MARGIN  = 18                          # margem de auto_page_break

HEADER_BG  = (220, 230, 245)
STRIPE_BG  = (248, 250, 252)
BORDER_CLR = (180, 180, 180)


# ── Sanitização ────────────────────────────────────────────────────

_UNICODE_MAP = {
    "\u2013": "-", "\u2014": "--",
    "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"',
    "\u2026": "...", "\u2022": "-",
    "\u2192": "->",
    "\u00b2": "2", "\u00b3": "3", "\u00b0": "o",
    "\u20ac": "EUR",
    "\u2713": "OK", "\u2714": "OK", "\u274c": "X",
    "\u25ba": ">", "\u25cf": "*",
    "\u00e0": "a", "\u00e1": "a", "\u00e2": "a", "\u00e3": "a",
    "\u00e8": "e", "\u00e9": "e", "\u00ea": "e",
    "\u00ec": "i", "\u00ed": "i", "\u00ee": "i",
    "\u00f2": "o", "\u00f3": "o", "\u00f4": "o", "\u00f5": "o",
    "\u00f9": "u", "\u00fa": "u", "\u00fb": "u", "\u00fc": "u",
    "\u00e7": "c", "\u00f1": "n",
    "\u00c0": "A", "\u00c1": "A", "\u00c2": "A", "\u00c3": "A",
    "\u00c8": "E", "\u00c9": "E", "\u00ca": "E",
    "\u00cc": "I", "\u00cd": "I", "\u00ce": "I",
    "\u00d2": "O", "\u00d3": "O", "\u00d4": "O", "\u00d5": "O",
    "\u00d9": "U", "\u00da": "U", "\u00db": "U", "\u00dc": "U",
    "\u00c7": "C", "\u00d1": "N",
}


def _s(text: str) -> str:
    for src, dst in _UNICODE_MAP.items():
        text = text.replace(src, dst)
    text = re.sub(r"\*+(.+?)\*+", r"\1", text)
    text = re.sub(r"_{1,2}(.+?)_{1,2}", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text.encode("latin-1", errors="replace").decode("latin-1")


# ── Parser Markdown → blocos ───────────────────────────────────────

def _parse_table(block: List[str]) -> Tuple[List[str], List[List[str]]]:
    headers: List[str] = []
    rows: List[List[str]] = []
    for i, raw in enumerate(block):
        raw = raw.strip()
        if not raw.startswith("|"):
            continue
        cells = [c.strip() for c in raw.split("|")[1:-1]]
        if i == 0:
            headers = cells
        elif re.match(r"^[\s\-:|]+$", raw.replace("|", "")):
            continue
        else:
            rows.append(cells)
    return headers, rows


def parse_markdown(md_text: str) -> List[Dict[str, Any]]:
    """Converte Markdown para lista de blocos tipados."""
    blocks = []
    lines = md_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Heading (# a ####)
        m = re.match(r"^(#{1,4})\s+(.*)", stripped)
        if m:
            blocks.append({"type": "heading", "level": len(m.group(1)), "text": m.group(2)})
            i += 1
            continue

        # Tabela Markdown
        if "|" in line and i + 1 < len(lines) and re.match(r"^\s*\|[\s\-:|]+\|\s*$", lines[i + 1]):
            table_lines = []
            while i < len(lines) and "|" in lines[i]:
                table_lines.append(lines[i])
                i += 1
            headers, rows = _parse_table(table_lines)
            if headers and rows:
                blocks.append({"type": "table", "headers": headers, "rows": rows})
            continue

        # Separador
        if stripped in ("---", "***", "___"):
            blocks.append({"type": "separator"})
            i += 1
            continue

        # Item de lista
        if stripped.startswith("- ") or stripped.startswith("* "):
            indent = len(line) - len(line.lstrip())
            blocks.append({"type": "list_item", "text": stripped[2:], "indent": indent})
            i += 1
            continue

        # Parágrafo
        if stripped:
            blocks.append({"type": "paragraph", "text": stripped})
        else:
            blocks.append({"type": "blank"})
        i += 1

    return blocks


def group_sections(blocks: List[Dict]) -> List[List[Dict]]:
    """Agrupa blocos em secções delimitadas por headings de nível 2-4.
    Cada secção começa num heading e inclui todo o conteúdo até ao próximo heading do mesmo nível ou superior."""
    sections = []
    current = []
    current_level = 0

    for block in blocks:
        if block["type"] == "heading":
            lvl = block["level"]
            if lvl <= 2:
                # H1/H2 — iniciam uma nova secção principal, não agrupam com tabela
                if current:
                    sections.append(current)
                current = [block]
                current_level = lvl
            else:
                # H3/H4 — iniciam uma nova subsecção irmã
                if current:
                    sections.append(current)
                current = [block]
                current_level = lvl
        else:
            current.append(block)

    if current:
        sections.append(current)
    return sections


# ── Larguras de coluna ─────────────────────────────────────────────

def _col_widths(pdf: "ArqDentPDF", headers: List[str], rows: List[List[str]]) -> List[float]:
    n = len(headers)
    if n == 0:
        return []

    pdf.set_font("Helvetica", "B", 7)
    natural = []
    for i in range(n):
        texts = [_s(headers[i])] + [_s(r[i]) if i < len(r) else "" for r in rows]
        max_w = max((pdf.get_string_width(t) for t in texts), default=MIN_COL_W)
        natural.append(max(max_w + 6, MIN_COL_W))

    total = sum(natural)
    if total <= USABLE_W:
        factor = USABLE_W / total
        return [w * factor for w in natural]

    # Comprimir; nunca abaixo de MIN_COL_W
    factor = USABLE_W / total
    widths = [max(w * factor, MIN_COL_W) for w in natural]
    overshoot = sum(widths) - USABLE_W
    if overshoot > 0:
        reducible = [(i, widths[i] - MIN_COL_W) for i in range(n) if widths[i] > MIN_COL_W]
        total_red = sum(r for _, r in reducible)
        if total_red > 0:
            for idx, r in reducible:
                widths[idx] -= overshoot * (r / total_red)
    return widths


# ── Estimativa de altura ───────────────────────────────────────────

def _estimate_heading_height(level: int) -> float:
    return {1: 14, 2: 12, 3: 9, 4: 8}.get(level, 8)


def _estimate_table_height(pdf: "ArqDentPDF", headers: List[str], rows: List[List[str]]) -> float:
    widths = _col_widths(pdf, headers, rows)
    total = ROW_H * 1.2  # cabeçalho

    pdf.set_font("Helvetica", "", 7.5)
    for row in rows:
        max_lines = 1
        for i, cell in enumerate(row):
            w = max(widths[i] - 2 if i < len(widths) else 20, MIN_COL_W)
            try:
                lines = pdf.multi_cell(w, ROW_H, _s(cell), split_only=True)
                max_lines = max(max_lines, len(lines))
            except Exception:
                pass
        total += ROW_H * max_lines

    return total


def _available_page_height(pdf: "ArqDentPDF") -> float:
    """Altura disponível na página atual (abaixo da posição Y actual)."""
    return pdf.h - pdf.get_y() - H_MARGIN - FOOTER_H


def _full_page_height(pdf: "ArqDentPDF") -> float:
    """Usable height of a fresh page."""
    return pdf.h - HEADER_H - H_MARGIN - FOOTER_H


# ── Classe PDF ────────────────────────────────────────────────────

class ArqDentPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(15, 52, 96)
        self.cell(93, 7, "ArqDent", border=0, align=Align.L, new_x="RIGHT", new_y="TOP")
        self.set_font("Helvetica", "", 7)
        self.set_text_color(130, 130, 130)
        self.cell(93, 7, "Mapa de Quantidades e Analise", border=0, align=Align.R,
                  new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*BORDER_CLR)
        self.set_line_width(0.4)
        self.line(MARGIN, self.get_y(), PAGE_W - MARGIN, self.get_y())
        self.ln(3)
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(160, 160, 160)
        self.cell(0, 8, f"Pagina {self.page_no()}/{{nb}}  |  ArqDent", align=Align.C)

    # ── Renderizadores individuais ──────────────────────────────────

    def render_heading(self, level: int, text: str):
        sizes = {1: 13, 2: 11, 3: 9.5, 4: 9}
        gaps  = {1: 4,  2: 4,  3: 3,   4: 2}
        size = sizes.get(level, 9)
        gap  = gaps.get(level, 2)
        self.ln(gap)
        self.set_font("Helvetica", "B", size)
        self.set_text_color(15, 52, 96)
        self.multi_cell(0, 6, _s(text))
        if level <= 2:
            self.set_draw_color(15, 52, 96 if level == 1 else 150)
            self.set_line_width(0.5 if level == 1 else 0.3)
            self.line(MARGIN, self.get_y(), PAGE_W - MARGIN, self.get_y())
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def render_paragraph(self, text: str):
        self.set_font("Helvetica", "", 8.5)
        self.multi_cell(0, 5, _s(text))
        self.ln(1)

    def render_list_item(self, text: str, indent: int = 0):
        self.set_font("Helvetica", "", 8.5)
        x = MARGIN + max(indent * 2, 0)
        self.set_x(x)
        self.multi_cell(USABLE_W - (x - MARGIN), 5, "- " + _s(text))

    def render_separator(self):
        self.ln(2)
        self.set_draw_color(*BORDER_CLR)
        self.set_line_width(0.2)
        self.line(MARGIN, self.get_y(), PAGE_W - MARGIN, self.get_y())
        self.ln(3)

    def _draw_table_header(self, headers: List[str], widths: List[float], font_size: float):
        self.set_font("Helvetica", "B", font_size)
        self.set_fill_color(*HEADER_BG)
        self.set_draw_color(*BORDER_CLR)
        self.set_text_color(15, 52, 96)
        for i, h in enumerate(headers):
            self.cell(widths[i], ROW_H, _s(h), border=1, fill=True, align=Align.C)
        self.ln()
        self.set_text_color(0, 0, 0)

    def render_table(self, headers: List[str], rows: List[List[str]]):
        if not headers:
            return

        n = len(headers)
        widths = _col_widths(self, headers, rows)
        font_size = 7.5

        if sum(widths) > USABLE_W + 0.5:
            ratio = USABLE_W / sum(widths)
            widths = [max(w * ratio, MIN_COL_W) for w in widths]
            font_size = max(6.0, font_size * ratio)

        self._draw_table_header(headers, widths, font_size)

        self.set_font("Helvetica", "", font_size)
        self.set_draw_color(*BORDER_CLR)

        for row_idx, row in enumerate(rows):
            cells = [_s(row[i]) if i < len(row) else "" for i in range(n)]

            max_lines = 1
            for i in range(n):
                w = max(widths[i] - 2, MIN_COL_W)
                try:
                    lns = self.multi_cell(w, ROW_H, cells[i], split_only=True)
                    max_lines = max(max_lines, len(lns))
                except Exception:
                    pass

            cell_h = ROW_H * max_lines

            # Quebra de página mantendo cabeçalho
            if self.get_y() + cell_h > self.h - self.b_margin - 5:
                self.add_page()
                self._draw_table_header(headers, widths, font_size)
                self.set_font("Helvetica", "", font_size)

            x0 = self.get_x()
            y0 = self.get_y()

            # Fundo zebra
            self.set_fill_color(*(STRIPE_BG if row_idx % 2 == 1 else (255, 255, 255)))
            x_cur = x0
            for w in widths:
                self.rect(x_cur, y0, w, cell_h, style="F")
                x_cur += w

            # Texto
            for i in range(n):
                self.set_xy(x0 + sum(widths[:i]) + 1, y0)
                w_text = max(widths[i] - 2, MIN_COL_W)
                try:
                    self.multi_cell(w_text, ROW_H, cells[i], border=0, align=Align.L)
                except Exception:
                    pass

            # Bordas
            x_cur = x0
            for w in widths:
                self.rect(x_cur, y0, w, cell_h, style="D")
                x_cur += w

            self.set_xy(x0, y0 + cell_h)

        self.ln(4)

    # ── Renderização de secção completa ────────────────────────────

    def render_section(self, section: List[Dict]):
        """Renderiza uma secção garantindo que não é dividida entre páginas."""
        # Estimar altura total da secção
        total_h = 0
        for block in section:
            t = block["type"]
            if t == "heading":
                total_h += _estimate_heading_height(block["level"])
            elif t == "table":
                total_h += _estimate_table_height(self, block["headers"], block["rows"])
            elif t == "paragraph":
                total_h += 7
            elif t == "list_item":
                total_h += 5
            elif t == "separator":
                total_h += 5
            elif t == "blank":
                total_h += 2

        available = _available_page_height(self)
        full_page = _full_page_height(self)

        # Se a secção cabe numa página completa mas não no espaço restante → nova página
        if total_h <= full_page and total_h > available:
            self.add_page()

        # Renderizar cada bloco
        for block in section:
            t = block["type"]
            if t == "heading":
                self.render_heading(block["level"], block["text"])
            elif t == "table":
                self.render_table(block["headers"], block["rows"])
            elif t == "paragraph":
                self.render_paragraph(block["text"])
            elif t == "list_item":
                self.render_list_item(block["text"], block.get("indent", 0))
            elif t == "separator":
                self.render_separator()
            elif t == "blank":
                if self.get_y() < self.h - self.b_margin - 8:
                    self.ln(2)


# ── API Pública ────────────────────────────────────────────────────

def markdown_to_pdf(md_text: str) -> bytes:
    """Converte Markdown para PDF e devolve bytes."""
    md_text = _s(md_text)

    blocks = parse_markdown(md_text)
    sections = group_sections(blocks)

    pdf = ArqDentPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=H_MARGIN)
    pdf.set_margins(left=MARGIN, top=14, right=MARGIN)
    pdf.add_page()

    for section in sections:
        pdf.render_section(section)

    pdf_path = os.path.join(tempfile.gettempdir(), "relatorio_arqdent.pdf")
    pdf.output(pdf_path)
    with open(pdf_path, "rb") as f:
        return f.read()
