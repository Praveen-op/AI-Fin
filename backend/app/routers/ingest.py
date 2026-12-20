"""Channel adapters routing manual, OCR, and voice inputs into the Unified Pipeline."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.database import get_db
from app.schemas import ManualIngestRequest, TextIngestRequest
from app.security import get_current_user
from app.services.ocr_service import extract_receipt_text, get_ocr_engine_status
from app.services.orchestrator import run_unified_pipeline
from app.services.tamil_translator import contains_tamil, translate_tamil_to_english
from app.services.voice_service import get_voice_engine_status, transcribe_audio_bytes

router = APIRouter(prefix="/api/ingest", tags=["Ingestion"])


@router.get("/engines")
async def get_ingest_engines() -> dict[str, Any]:
    """Return status of OCR (OCRia-nano 1.5 + LiteParse) and Voice (Whisper) engines."""
    return {
        "ocr": get_ocr_engine_status(),
        "voice": get_voice_engine_status(),
    }


@router.post("/manual")
async def ingest_manual(
    payload: ManualIngestRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Ingest a manual form entry through the Unified Transaction Pipeline."""
    result = await run_unified_pipeline(
        db,
        current_user["id"],
        source="manual",
        raw_text=payload.description or payload.item,
        payload=payload.model_dump(),
        default_type=payload.type,
        auto_confirm=not payload.require_confirmation,
    )
    return result


@router.post("/ocr")
async def ingest_ocr_file(
    file: UploadFile = File(...),
    default_type: str = Form("expense"),
    category: str | None = Form(None),
    subcategory: str | None = Form(None),
    require_confirmation: bool = Form(True),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Upload a receipt image, PDF, or text file, extract via LiteParse/OCRia-nano, and queue or post."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    ocr_out = await extract_receipt_text(
        file_bytes=data,
        filename=file.filename or "receipt",
        content_type=file.content_type or "",
    )
    result = await run_unified_pipeline(
        db,
        current_user["id"],
        source="ocr",
        raw_text=ocr_out["text"],
        payload={
            "category": category,
            "subcategory": subcategory,
            "item": ocr_out.get("fallback_item", ""),
        },
        default_type=default_type if default_type in ("expense", "income") else "expense",
        auto_confirm=not require_confirmation,
        metadata={"ocr_engine": ocr_out["engine"], **ocr_out.get("metadata", {})},
    )
    result["extracted_text"] = ocr_out["text"]
    result["engine"] = ocr_out["engine"]
    return result


@router.post("/ocr-text")
async def ingest_ocr_text(
    payload: TextIngestRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Ingest raw receipt text/Markdown directly through the OCR pipeline stage."""
    result = await run_unified_pipeline(
        db,
        current_user["id"],
        source="ocr",
        raw_text=payload.text,
        payload={"category": payload.category, "subcategory": payload.subcategory},
        default_type=payload.default_type,
        auto_confirm=not payload.require_confirmation,
        metadata={"ocr_engine": "ocr-text"},
    )
    result["extracted_text"] = payload.text
    result["engine"] = "ocr-text"
    return result


@router.post("/voice")
async def ingest_voice_audio(
    file: UploadFile = File(...),
    default_type: str = Form("expense"),
    category: str | None = Form(None),
    subcategory: str | None = Form(None),
    language: str = Form("en"),
    task: str | None = Form(None),
    require_confirmation: bool = Form(True),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Upload microphone/audio file, transcribe via Whisper, and queue confirmation draft."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )

    try:
        stt = await transcribe_audio_bytes(
            data,
            filename=file.filename or "recording.webm",
            language=language,
            task=task,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    transcript = stt["transcript"]
    if not transcript:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech detected in audio recording.",
        )

    result = await run_unified_pipeline(
        db,
        current_user["id"],
        source="voice",
        raw_text=transcript,
        payload={"category": category, "subcategory": subcategory},
        default_type=default_type if default_type in ("expense", "income") else "expense",
        auto_confirm=not require_confirmation,
        metadata={
            "voice_engine": stt["engine"],
            "language": stt.get("language"),
            "source_language": stt.get("source_language", language),
            "requested_language": language,
            "task": stt.get("task", "transcribe"),
        },
    )
    result["transcript"] = transcript
    result["engine"] = stt["engine"]
    result["language"] = stt.get("language")
    result["source_language"] = stt.get("source_language", language)
    result["task"] = stt.get("task", "transcribe")
    return result


@router.post("/voice-text")
async def ingest_voice_text(
    payload: TextIngestRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Voice text / Google Web Speech endpoint:
    When Tamil ('ta') is used, converts Tamil transcript into English first,
    then feeds the English text into the standard Unified Transaction Pipeline.
    """
    raw_input = payload.text.strip()
    is_tamil = payload.language == "ta" or contains_tamil(raw_input)
    pipeline_text = raw_input
    translation_engine = None

    if is_tamil:
        tr = translate_tamil_to_english(raw_input)
        pipeline_text = tr["english_text"]
        translation_engine = tr["translation_engine"]

    engine_name = payload.voice_engine or (
        "google-web-speech:ta-IN" if payload.language == "ta" else "transcript-fallback"
    )
    result = await run_unified_pipeline(
        db,
        current_user["id"],
        source="voice",
        raw_text=pipeline_text,
        payload={"category": payload.category, "subcategory": payload.subcategory},
        default_type=payload.default_type,
        auto_confirm=not payload.require_confirmation,
        metadata={
            "voice_engine": engine_name,
            "requested_language": payload.language,
            "source_language": "ta" if is_tamil else "en",
            "language": "en",
            "original_tamil_text": raw_input if is_tamil else None,
            "translated_english_text": pipeline_text if is_tamil else None,
            "translation_engine": translation_engine,
        },
    )
    result["transcript"] = pipeline_text
    if is_tamil:
        result["original_transcript"] = raw_input
        result["translation_engine"] = translation_engine
    result["engine"] = engine_name
    result["language"] = "en"
    result["source_language"] = "ta" if is_tamil else "en"
    return result
