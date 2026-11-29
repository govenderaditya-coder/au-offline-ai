#!/usr/bin/env python3
"""
AU Document Parser — Multi-Format Layout-Aware Document & OCR Processing Engine.

Supports:
- PDF (.pdf) via pypdf + pdftotext + scanned-PDF Apple Vision OCR fallback
- PowerPoint (.pptx) slides, titles & speaker notes
- Word (.docx) paragraphs & tables
- Excel (.xlsx) worksheets as Markdown tables
- HTML (.html, .htm) readable text extraction
- Apple / Rich Text (.rtf, .doc, .odt) via macOS textutil
- Images & Handwriting (.png, .jpg, .jpeg, .heic, .tiff, .bmp, .webp) via Apple Vision OCR
- CSV / TSV, Markdown, Plain Text & Source Code
"""

import os
import re
import csv
import io
import shutil
import subprocess
import tempfile
from typing import List, Dict, Any, Optional


class DocumentChunk:
    """Represents a semantic document section with layout metadata."""

    def __init__(self, content: str, chunk_type: str = "text", heading: str = "", metadata: Optional[Dict[str, Any]] = None):
        self.content = content
        self.chunk_type = chunk_type  # "text", "table", "code", "list", "slide", "ocr"
        self.heading = heading
        self.metadata = metadata or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "content": self.content,
            "type": self.chunk_type,
            "heading": self.heading,
            "metadata": self.metadata,
        }

    def __repr__(self) -> str:
        return f"<DocumentChunk type={self.chunk_type} heading='{self.heading}' length={len(self.content)}>"


class AUDocumentParser:
    """Layout-aware universal document parser and chunker for local offline RAG."""

    IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".heic", ".webp", ".bmp", ".tiff", ".tif"})
    DOCUMENT_TEXTUTIL_EXTS = frozenset({".rtf", ".doc", ".odt", ".webarchive"})

    @staticmethod
    def _resolve_ocr_binary() -> str:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.abspath(os.path.join(script_dir, "..", "..", "tools", "au-ocr")),
            os.path.abspath(os.path.join(os.getcwd(), "tools", "au-ocr")),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        return candidates[0]

    @classmethod
    def _ocr_image_raw(cls, image_path: str) -> str:
        ocr_bin = cls._resolve_ocr_binary()
        if os.path.isfile(ocr_bin):
            try:
                proc = subprocess.run([ocr_bin, image_path], capture_output=True, text=True, timeout=30)
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip()
            except Exception:
                pass
        try:
            from au_photo_ocr import AUPhotoOCR
            res = AUPhotoOCR().ocr_image(image_path)
            if res.get("success") and res.get("text"):
                return res["text"]
        except Exception:
            pass
        return ""

    @classmethod
    def _extract_pdf_text(cls, path: str) -> str:
        pages_text: List[str] = []
        # 1. pypdf extraction preserving page breaks as Markdown headers
        try:
            import pypdf
            reader = pypdf.PdfReader(path)
            for idx, page in enumerate(reader.pages, 1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages_text.append(f"## Page {idx}\n\n{txt}")
        except Exception:
            pages_text = []

        joined = "\n\n".join(pages_text).strip()
        # 2. Fallback to pdftotext if pypdf produced minimal text
        if len(joined) < 80 and shutil.which("pdftotext"):
            try:
                proc = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=45)
                if proc.returncode == 0 and len(proc.stdout.strip()) > len(joined):
                    joined = proc.stdout.strip()
            except Exception:
                pass

        # 3. Scanned PDF fallback -> render up to 12 pages via pdftoppm + Apple Vision OCR
        if len(joined.strip()) < 80 and shutil.which("pdftoppm"):
            with tempfile.TemporaryDirectory() as tmpdir:
                try:
                    subprocess.run(
                        ["pdftoppm", "-png", "-f", "1", "-l", "12", "-r", "150", path, os.path.join(tmpdir, "page")],
                        capture_output=True, text=True, timeout=60,
                    )
                    imgs = sorted(f for f in os.listdir(tmpdir) if f.endswith(".png"))
                    ocr_pages = []
                    for i, img_name in enumerate(imgs, 1):
                        txt = cls._ocr_image_raw(os.path.join(tmpdir, img_name))
                        if txt:
                            ocr_pages.append(f"## Page {i} (OCR)\n\n{txt}")
                    if ocr_pages:
                        joined = "\n\n".join(ocr_pages)
                except Exception:
                    pass
        return joined

    @classmethod
    def _extract_pptx_text(cls, path: str) -> str:
        from pptx import Presentation
        prs = Presentation(path)
        slides_md: List[str] = []
        for idx, slide in enumerate(prs.slides, 1):
            title_txt = ""
            if slide.shapes.title and getattr(slide.shapes.title, "text", ""):
                title_txt = slide.shapes.title.text.strip()
            body_parts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    t = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                    if t and t != title_txt:
                        body_parts.append(t)
                elif shape.has_table:
                    rows = []
                    for row in shape.table.rows:
                        rows.append(" | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells))
                    if rows:
                        body_parts.append("\n".join(rows))
            notes = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            header = f"## Slide {idx}: {title_txt}" if title_txt else f"## Slide {idx}"
            sec = [header] + body_parts
            if notes:
                sec.append(f"*Speaker Notes:* {notes}")
            if body_parts or title_txt or notes:
                slides_md.append("\n\n".join(sec))
        return "\n\n".join(slides_md)

    @classmethod
    def _extract_docx_text(cls, path: str) -> str:
        import docx
        document = docx.Document(path)
        parts: List[str] = []
        for para in document.paragraphs:
            txt = para.text.strip()
            if not txt:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if "heading 1" in style_name or "title" in style_name:
                parts.append(f"# {txt}")
            elif "heading 2" in style_name:
                parts.append(f"## {txt}")
            elif "heading" in style_name:
                parts.append(f"### {txt}")
            else:
                parts.append(txt)
        for table in document.tables:
            rows = []
            for r in table.rows:
                rows.append("| " + " | ".join(c.text.strip().replace("\n", " ") for c in r.cells) + " |")
            if len(rows) >= 1:
                cols = rows[0].count("|") - 1
                sep = "| " + " | ".join(["---"] * max(1, cols)) + " |"
                parts.append("\n".join([rows[0], sep] + rows[1:]))
        return "\n\n".join(parts)

    @classmethod
    def _extract_xlsx_text(cls, path: str) -> str:
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheets_md: List[str] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_str = []
            for row in ws.iter_rows(values_only=True):
                vals = ["" if v is None else str(v).strip().replace("\n", " ") for v in row]
                if any(vals):
                    rows_str.append(vals)
            if not rows_str:
                continue
            max_cols = max(len(r) for r in rows_str)
            header = rows_str[0] + [""] * (max_cols - len(rows_str[0]))
            lines = [
                f"## Sheet: {sheet_name}",
                "| " + " | ".join(header) + " |",
                "| " + " | ".join(["---"] * max_cols) + " |",
            ]
            for r in rows_str[1:200]:
                padded = r + [""] * (max_cols - len(r))
                lines.append("| " + " | ".join(padded[:max_cols]) + " |")
            sheets_md.append("\n".join(lines))
        wb.close()
        return "\n\n".join(sheets_md)

    @classmethod
    def _extract_html_text(cls, path: str) -> str:
        from bs4 import BeautifulSoup
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            soup = BeautifulSoup(f.read(), "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
        return "\n".join(lines)

    @classmethod
    def extract_raw_text(cls, file_path: str) -> str:
        """Extracts readable UTF-8 text from any supported document or image format."""
        path = os.path.expanduser(file_path)
        if not os.path.exists(path):
            raise FileNotFoundError(f"File not found: {path}")

        ext = os.path.splitext(path)[1].lower()
        if ext == ".pdf":
            return cls._extract_pdf_text(path)
        if ext == ".pptx":
            return cls._extract_pptx_text(path)
        if ext == ".docx":
            return cls._extract_docx_text(path)
        if ext == ".xlsx":
            return cls._extract_xlsx_text(path)
        if ext in (".html", ".htm"):
            return cls._extract_html_text(path)
        if ext in cls.IMAGE_EXTENSIONS:
            txt = cls._ocr_image_raw(path)
            return f"# OCR Extracted Notes: {os.path.basename(path)}\n\n{txt}" if txt else ""
        if ext in cls.DOCUMENT_TEXTUTIL_EXTS and shutil.which("textutil"):
            try:
                proc = subprocess.run(["textutil", "-convert", "txt", "-stdout", path], capture_output=True, text=True, timeout=30)
                if proc.returncode == 0:
                    return proc.stdout
            except Exception:
                pass

        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    @staticmethod
    def csv_to_markdown_table(csv_content: str, delimiter: str = ",") -> str:
        """Converts raw CSV/TSV text into a clean Markdown table."""
        try:
            reader = csv.reader(io.StringIO(csv_content.strip()), delimiter=delimiter)
            rows = list(reader)
            if not rows:
                return ""

            header = rows[0]
            if not any(header):
                return ""

            col_count = len(header)
            header_line = "| " + " | ".join([c.strip() for c in header]) + " |"
            sep_line = "| " + " | ".join(["---"] * col_count) + " |"

            body_lines = []
            for row in rows[1:]:
                padded = row + [""] * (col_count - len(row))
                padded = padded[:col_count]
                clean_cols = [c.strip().replace("\n", " ") for c in padded]
                body_lines.append("| " + " | ".join(clean_cols) + " |")

            return "\n".join([header_line, sep_line] + body_lines)
        except Exception:
            return csv_content

    @classmethod
    def parse_file(cls, file_path: str, max_chunk_chars: int = 1500) -> List[DocumentChunk]:
        """Parses any supported file (PDF, PPTX, DOCX, XLSX, OCR image, CSV, MD/TXT) into semantic chunks."""
        path = os.path.expanduser(file_path)
        if not os.path.exists(path):
            raise FileNotFoundError(f"File not found: {path}")

        ext = os.path.splitext(path)[1].lower()
        raw_text = cls.extract_raw_text(path)

        if ext in (".csv", ".tsv"):
            delimiter = "\t" if ext == ".tsv" else ","
            table_md = cls.csv_to_markdown_table(raw_text, delimiter=delimiter)
            fname = os.path.basename(path)
            return [DocumentChunk(
                content=f"### Table: {fname}\n\n{table_md}",
                chunk_type="table",
                heading=fname,
                metadata={"file": path, "rows": raw_text.count("\n")},
            )]

        if not raw_text.strip():
            return [DocumentChunk(
                content=f"(No extractable text found in {os.path.basename(path)})",
                chunk_type="text",
                heading=os.path.basename(path),
                metadata={"file": path, "char_count": 0},
            )]

        return cls.chunk_markdown_content(raw_text, file_name=os.path.basename(path), max_chunk_chars=max_chunk_chars)

    @classmethod
    def chunk_markdown_content(cls, text: str, file_name: str = "", max_chunk_chars: int = 1500) -> List[DocumentChunk]:
        """
        Splits Markdown or plain text into semantic chunks based on headers,
        ensuring code blocks and tables are never severed in the middle.
        """
        chunks: List[DocumentChunk] = []
        lines = text.split("\n")

        current_heading = file_name or "General"
        current_lines: List[str] = []
        in_code_block = False
        in_table_block = False

        def flush_chunk(ctype: str = "text"):
            nonlocal current_lines
            content = "\n".join(current_lines).strip()
            if content:
                chunks.append(DocumentChunk(
                    content=content,
                    chunk_type=ctype,
                    heading=current_heading,
                    metadata={"file": file_name, "char_count": len(content)},
                ))
            current_lines = []

        for line in lines:
            trimmed = line.strip()

            if trimmed.startswith("```"):
                if in_code_block:
                    current_lines.append(line)
                    in_code_block = False
                    flush_chunk("code")
                    continue
                else:
                    if current_lines and len("\n".join(current_lines)) > 200:
                        flush_chunk("text")
                    in_code_block = True
                    current_lines.append(line)
                    continue

            if in_code_block:
                current_lines.append(line)
                continue

            is_table_line = trimmed.startswith("|") and trimmed.endswith("|")
            if is_table_line:
                if not in_table_block:
                    if current_lines:
                        flush_chunk("text")
                    in_table_block = True
                current_lines.append(line)
                continue
            elif in_table_block:
                in_table_block = False
                flush_chunk("table")

            header_match = re.match(r"^(#{1,4})\s+(.+)$", line)
            if header_match:
                if current_lines:
                    flush_chunk("text")
                current_heading = header_match.group(2).strip()
                current_lines.append(line)
                continue

            current_lines.append(line)

            current_length = sum(len(l) for l in current_lines)
            if current_length >= max_chunk_chars and (not trimmed or trimmed.endswith(".")):
                flush_chunk("text")

        if current_lines:
            flush_chunk("code" if in_code_block else ("table" if in_table_block else "text"))

        return chunks


def parse_document_layout(file_path: str, max_chunk_chars: int = 1500) -> List[Dict[str, Any]]:
    """Module-level helper returning dict chunks for AUProjectHub and AUEmbeddingEngine."""
    return [c.to_dict() for c in AUDocumentParser.parse_file(file_path, max_chunk_chars=max_chunk_chars)]


if __name__ == "__main__":
    sample = "# Study Guide Test\n## Paging\nFixed-size frames map virtual pages to physical frames."
    print("Chunks:", len(AUDocumentParser.chunk_markdown_content(sample, "test.md")))
