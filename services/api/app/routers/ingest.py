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
from app.schemas.wine import IngestParseResponse, InputType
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
    image_bytes: bytes | None = None
    image_mime = "image/jpeg"
    input_type: InputType = "text"
    payload_ref: str | None = None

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
            if extracted.page_images:
                image_bytes = extracted.page_images[0]
                image_mime = "image/jpeg"
        else:
            image_bytes = file_bytes
            image_mime = file.content_type or "image/jpeg"
    else:
        # Text input: enforce Free-tier length & single-line rules
        if user.tier == "free":
            check = validate_free_search_input(raw_text)
            if not check.valid:
                raise HTTPException(status_code=403, detail=check.reason)

    items, model_used, latency_ms = await parse_wine_input(
        db,
        raw_text=raw_text,
        image_bytes=image_bytes,
        image_mime_type=image_mime,
        country_code=cc,
        llm_provider_override=x_llm_provider,
    )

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
        latency_ms=latency_ms,
    )
