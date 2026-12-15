import uuid

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.entitlements import (
    COUNTRY_TIMEZONES,
    can_access_batch_ingest,
    validate_free_search_input,
)
from app.db.models import ScanSession
from app.db.session import get_db
from app.schemas.wine import IngestParseResponse, InputType, PageExtractionReport, ParsedWineItem
from app.services.ingest.extractors import extract_from_excel_or_csv, extract_from_pdf
from app.services.ingest.parser import compute_tier_breakdown, parse_wine_input

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])

LARGE_MENU_THRESHOLD = 15


def _detect_file_input_type(filename: str, content_type: str | None) -> InputType:
    lower = filename.lower()
    if lower.endswith((".xlsx", ".xls", ".csv")):
        return "excel"
    if lower.endswith(".pdf") or (content_type and "pdf" in content_type.lower()):
        return "pdf"
    if lower.endswith((".jpg", ".jpeg", ".png", ".webp", ".heic")) or (
        content_type and content_type.lower().startswith("image/")
    ):
        return "image"
    raise HTTPException(status_code=400, detail=f"Unsupported file format: {filename}")


@router.post("/parse", response_model=IngestParseResponse)
async def parse_omni_input(
    text: str | None = Form(default=None),
    country_code: str = Form(default="CN"),
    file: UploadFile | None = File(default=None),
    x_llm_provider: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestParseResponse:
    cc = country_code.upper()
    if cc not in COUNTRY_TIMEZONES:
        raise HTTPException(status_code=400, detail=f"Unsupported country_code: {cc}")

    if not text and file is None:
        raise HTTPException(status_code=400, detail="请提供酒款文本或上传酒单文件")

    raw_text = (text or "").strip()
    page_images: list[tuple[int, bytes]] = []
    image_mime = "image/jpeg"
    input_type: InputType = "text"
    payload_ref: str | None = None
    page_report: PageExtractionReport | None = None

    if file is not None:
        if not can_access_batch_ingest(user.tier):
            raise HTTPException(
                status_code=403,
                detail="图片、Excel 及 PDF 酒单批量核查仅限内测（Beta）与 Pro 会员",
            )
        filename = file.filename or "upload"
        input_type = _detect_file_input_type(filename, file.content_type)
        file_bytes = await file.read()
        payload_ref = filename

        if input_type == "excel":
            extracted = extract_from_excel_or_csv(file_bytes, filename)
            raw_text = f"{raw_text}\n{extracted.text}".strip()
        elif input_type == "pdf":
            extracted = extract_from_pdf(file_bytes)
            if extracted.text:
                raw_text = f"{raw_text}\n{extracted.text}".strip()
            page_images = extracted.page_images
            image_mime = "image/jpeg"
            page_report = PageExtractionReport(
                total_pages=extracted.total_pages,
                processed_pages=[],
                failed_pages=[],
                skipped_pages=list(extracted.skipped_pages),
            )
        else:
            page_images = [(1, file_bytes)]
            image_mime = file.content_type or "image/jpeg"
    else:
        # Text input: enforce Free-tier length & single-line rules
        if user.tier == "free":
            check = validate_free_search_input(raw_text)
            if not check.valid:
                raise HTTPException(status_code=403, detail=check.reason)

    items: list[ParsedWineItem] = []
    model_used = "unknown"
    total_latency_ms = 0

    # Parse extracted text (if any, or when no images present)
    if raw_text or not page_images:
        text_items, model_used, lat = await parse_wine_input(
            db,
            raw_text=raw_text,
            image_bytes=None,
            image_mime_type=image_mime,
            country_code=cc,
            llm_provider_override=x_llm_provider,
        )
        items.extend(text_items)
        total_latency_ms += lat
        if page_report is not None and raw_text:
            # Record text pages as processed
            ocr_page_set = {pno for pno, _ in page_images}
            skip_set = set(page_report.skipped_pages)
            for pno in range(1, page_report.total_pages + 1):
                if pno not in ocr_page_set and pno not in skip_set:
                    page_report.processed_pages.append(pno)

    # #07: Process EVERY scanned/image page sequentially, recording success/failure per page
    for page_no, img_bytes in page_images:
        try:
            page_items, page_model, lat = await parse_wine_input(
                db,
                raw_text="" if input_type == "pdf" else raw_text,
                image_bytes=img_bytes,
                image_mime_type=image_mime,
                country_code=cc,
                llm_provider_override=x_llm_provider,
            )
            items.extend(page_items)
            model_used = page_model
            total_latency_ms += lat
            if page_report is not None:
                page_report.processed_pages.append(page_no)
        except Exception:
            if page_report is not None:
                page_report.failed_pages.append(page_no)
            else:
                raise

    if page_report is not None:
        page_report.processed_pages.sort()
        page_report.failed_pages.sort()
        page_report.skipped_pages.sort()

    session_id = uuid.uuid4()
    scan_session = ScanSession(
        id=session_id,
        user_id=user.user_id,
        input_type=input_type,
        country_code=cc,
        raw_payload_ref=payload_ref,
        parsed_items_json=[i.model_dump(mode="json") for i in items],
        status="parsed",
    )
    db.add(scan_session)
    await db.commit()

    return IngestParseResponse(
        scan_session_id=session_id,
        input_type=input_type,
        country_code=cc,
        total_count=len(items),
        requires_selection=len(items) > LARGE_MENU_THRESHOLD,
        tier_breakdown=compute_tier_breakdown(items),
        items=items,
        provider_used=model_used,
        latency_ms=total_latency_ms,
        page_report=page_report,
    )
