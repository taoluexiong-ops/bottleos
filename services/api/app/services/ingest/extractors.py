import csv
import io
from dataclasses import dataclass

import openpyxl
import pymupdf


@dataclass
class ExtractedPayload:
    text: str
    page_images: list[bytes]
    source_summary: str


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


def extract_from_pdf(file_bytes: bytes, max_image_pages: int = 6) -> ExtractedPayload:
    """
    Extract text directly from text-based PDFs.
    If the PDF has negligible embedded text (scanned menu), render pages to JPEG for VLM OCR.
    """
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    text_chunks: list[str] = []
    for idx, page in enumerate(doc):
        page_text = page.get_text("text").strip()
        if page_text:
            text_chunks.append(f"--- Page {idx + 1} ---\n{page_text}")

    combined_text = "\n".join(text_chunks).strip()
    page_images: list[bytes] = []

    # Fallback to VLM OCR when PDF is image-based
    if len(combined_text) < 40:
        for idx in range(min(len(doc), max_image_pages)):
            pix = doc[idx].get_pixmap(dpi=160)
            page_images.append(pix.tobytes("jpeg"))

    page_count = len(doc)
    doc.close()
    return ExtractedPayload(
        text=combined_text,
        page_images=page_images,
        source_summary=f"pdf_pages={page_count},ocr_pages={len(page_images)}",
    )
