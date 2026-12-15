import csv
import io
from dataclasses import dataclass, field

import openpyxl
import pymupdf


@dataclass
class ExtractedPayload:
    text: str
    page_images: list[tuple[int, bytes]]  # (1-indexed page_no, jpeg_bytes)
    source_summary: str
    total_pages: int = 0
    skipped_pages: list[int] = field(default_factory=list)


def extract_from_excel_or_csv(file_bytes: bytes, filename: str) -> ExtractedPayload:
    lower = filename.lower()
    lines: list[str] = []

    if lower.endswith(".csv"):
        decoded = file_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(decoded))
        for row in reader:
            cleaned = [cell.strip() for cell in row if cell and cell.strip()]
            if cleaned:
                lines.append(" | ".join(cleaned))
    else:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            lines.append(f"--- Sheet: {sheet_name} ---")
            for row in sheet.iter_rows(values_only=True):
                cleaned = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
                if cleaned:
                    lines.append(" | ".join(cleaned))
        wb.close()

    return ExtractedPayload(
        text="\n".join(lines),
        page_images=[],
        source_summary=f"excel_rows={len(lines)}",
    )


def extract_from_pdf(file_bytes: bytes, max_image_pages: int = 12) -> ExtractedPayload:
    """
    Hybrid PDF extractor (#07):
    - Extracts embedded text page-by-page.
    - For any page with negligible text (< 25 chars), renders that page to JPEG for VLM OCR
      so both pure-scanned AND mixed text+image PDFs are handled without dropping pages.
    - Reports skipped page numbers when page count exceeds max_image_pages.
    """
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    page_count = len(doc)
    text_chunks: list[str] = []
    page_images: list[tuple[int, bytes]] = []
    skipped_pages: list[int] = []

    for idx, page in enumerate(doc):
        page_no = idx + 1
        page_text = page.get_text("text").strip()
        if len(page_text) >= 25:
            text_chunks.append(f"--- Page {page_no} ---\n{page_text}")
        else:
            if len(page_images) < max_image_pages:
                pix = page.get_pixmap(dpi=160)
                page_images.append((page_no, pix.tobytes("jpeg")))
            else:
                skipped_pages.append(page_no)

    doc.close()
    combined_text = "\n".join(text_chunks).strip()
    return ExtractedPayload(
        text=combined_text,
        page_images=page_images,
        source_summary=f"pdf_pages={page_count},text_pages={len(text_chunks)},ocr_pages={len(page_images)},skipped={len(skipped_pages)}",
        total_pages=page_count,
        skipped_pages=skipped_pages,
    )
