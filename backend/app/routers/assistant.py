"""AI Financial Data Assistant endpoints (Ollama qwen2.5 + Python mode)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.database import get_db
from app.schemas import AssistantAskRequest
from app.security import get_current_user
from app.services.assistant_service import answer_finance_question, get_ollama_status
from app.services.voice_service import transcribe_audio_bytes

router = APIRouter(prefix="/api/assistant", tags=["AI Assistant"])


@router.get("/status")
async def assistant_status(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Return user's active AI mode ('qwen' or 'python') and Ollama qwen2.5 status."""
    ollama = get_ollama_status()
    return {
        "ai_mode": current_user.get("ai_mode", "qwen"),
        **ollama,
    }


@router.get("/suggestions")
async def assistant_suggestions(
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "suggestions": [
            "What are my expenses this month?",
            "Show spending by category this month",
            "What is my budget status?",
            "Show my income vs expenses this month",
            "Top merchants this month",
            "Any pending confirmations?",
        ]
    }


@router.post("/ask")
async def ask_assistant(
    payload: AssistantAskRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Answer a natural-language financial question over the authenticated user's DB data."""
    return await answer_finance_question(
        db=db,
        user=current_user,
        question=payload.question,
        default_month=payload.month,
        mode_override=payload.mode,
    )


@router.post("/voice-transcribe")
async def transcribe_assistant_voice(
    file: UploadFile = File(...),
    language: str = Form("en"),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Transcribe a spoken assistant query without creating a transaction draft."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )
    try:
        stt = await transcribe_audio_bytes(
            data,
            filename=file.filename or "ask.webm",
            language=language,
            task="translate" if language == "ta" else "transcribe",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    transcript = (stt.get("transcript") or "").strip()
    if not transcript:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech detected in audio recording.",
        )
    return {
        "transcript": transcript,
        "engine": stt.get("engine"),
        "language": stt.get("language"),
    }
