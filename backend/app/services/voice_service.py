"""Milestone 5: Whisper voice transcription service with faster-whisper and transcript fallback."""

from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.tamil_translator import translate_tamil_to_english

_whisper_model_instance: Any = None
_whisper_load_error: str | None = None


TAMIL_INITIAL_PROMPT = (
    "நான் இன்னைக்கு ஐந்நூறு ரூபாய்க்கு பீன்ஸ் வாங்கினேன். ரூபாய், செலவு, வரவு, சம்பளம், மளிகை, காய்கறி, கேரட், தக்காளி, காபி, பஸ், ஆட்டோ, பெட்ரோல், வாடகை."
)
ENGLISH_TRANSLATE_PROMPT = (
    "Today I bought beans, carrots, groceries, coffee, and bus ticket for 500 rupees."
)


def _normalize_whisper_language(language: str | None) -> str:
    """Restrict Whisper strictly to Tamil ('ta') or English ('en')."""
    if not language:
        return "en"
    lang = language.strip().lower()
    if lang in ("ta", "tamil", "ta-in"):
        return "ta"
    return "en"


def get_voice_engine_status() -> dict[str, Any]:
    """Report availability of Google STT, faster-whisper, openai-whisper, PyAV, and ffmpeg."""
    has_faster_whisper = importlib.util.find_spec("faster_whisper") is not None
    has_openai_whisper = importlib.util.find_spec("whisper") is not None
    has_speech_recognition = importlib.util.find_spec("speech_recognition") is not None
    has_pyav = importlib.util.find_spec("av") is not None
    has_ffmpeg = shutil.which("ffmpeg") is not None

    return {
        "configured_model": settings.whisper_model,
        "supported_languages": ["ta", "en"],
        "tamil_engine": "google-speech-to-text (browser Web Speech ta-IN / SpeechRecognition) -> English",
        "english_engine": f"faster-whisper:{settings.whisper_model}",
        "speech_recognition_installed": has_speech_recognition,
        "faster_whisper_installed": has_faster_whisper,
        "openai_whisper_installed": has_openai_whisper,
        "pyav_installed": has_pyav,
        "ffmpeg_on_path": has_ffmpeg,
        "audio_decode_ready": has_faster_whisper and (has_pyav or has_ffmpeg),
        "transcript_fallback_ready": True,
        "load_error": _whisper_load_error,
    }


def _get_faster_whisper_model() -> Any:
    global _whisper_model_instance, _whisper_load_error
    if _whisper_model_instance is not None:
        return _whisper_model_instance
    from faster_whisper import WhisperModel  # type: ignore

    try:
        _whisper_model_instance = WhisperModel(
            settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
        )
        _whisper_load_error = None
        return _whisper_model_instance
    except Exception as exc:
        _whisper_load_error = str(exc)
        raise


async def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    language: str | None = None,
    task: str | None = None,
) -> dict[str, Any]:
    """
    Transcribe uploaded microphone/file audio using faster-whisper (or openai-whisper fallback).
    Supports strictly Tamil ('ta') or English ('en').
    When language is 'ta', defaults to Whisper task='translate' to convert Tamil speech into English
    before passing the transcript into the Unified Transaction Pipeline.
    """
    if not audio_bytes:
        raise ValueError("Uploaded audio file is empty.")

    whisper_lang = _normalize_whisper_language(language)
    if task in ("transcribe", "translate"):
        whisper_task = task
    else:
        whisper_task = "translate" if whisper_lang == "ta" else "transcribe"
    ext = Path(filename or "recording.webm").suffix.lower() or ".webm"
    tmp_path = ""
    wav_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        # 0. For Tamil audio uploads, prefer Google Speech-to-Text (SpeechRecognition) -> English if installed
        if whisper_lang == "ta" and importlib.util.find_spec("speech_recognition") is not None:
            try:
                import av  # type: ignore
                import soundfile as sf  # type: ignore
                import numpy as np  # type: ignore
                import speech_recognition as sr  # type: ignore

                with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as wav_tmp:
                    wav_path = wav_tmp.name

                with av.open(tmp_path) as container:
                    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
                    pcm_frames = []
                    for frame in container.decode(audio=0):
                        for r_frame in resampler.resample(frame):
                            pcm_frames.append(r_frame.to_ndarray().reshape(-1))
                    if pcm_frames:
                        samples = np.concatenate(pcm_frames)
                        sf.write(wav_path, samples, 16000, subtype="PCM_16")

                recognizer = sr.Recognizer()
                with sr.AudioFile(wav_path) as source:
                    audio_data = recognizer.record(source)
                tamil_text = recognizer.recognize_google(audio_data, language="ta-IN")
                translated = translate_tamil_to_english(tamil_text)
                return {
                    "transcript": translated["english_text"],
                    "original_transcript": tamil_text,
                    "engine": "google-stt:ta-IN",
                    "translation_engine": translated["translation_engine"],
                    "language": "en",
                    "source_language": "ta",
                    "task": "translate",
                }
            except Exception:
                # Fall through to Whisper translation fallback if offline or SpeechRecognition fails
                pass

        # 1. Prefer faster-whisper
        if importlib.util.find_spec("faster_whisper") is not None:
            try:
                model = _get_faster_whisper_model()
                transcribe_kwargs: dict[str, Any] = {
                    "beam_size": 5,
                    "language": whisper_lang,
                    "task": whisper_task,
                }
                if whisper_lang == "ta":
                    transcribe_kwargs["vad_filter"] = True
                    transcribe_kwargs["initial_prompt"] = (
                        ENGLISH_TRANSLATE_PROMPT if whisper_task == "translate" else TAMIL_INITIAL_PROMPT
                    )
                segments, info = model.transcribe(tmp_path, **transcribe_kwargs)
                transcript = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
                return {
                    "transcript": transcript,
                    "engine": f"faster-whisper:{settings.whisper_model}",
                    "language": "en" if whisper_task == "translate" else whisper_lang,
                    "source_language": whisper_lang,
                    "task": whisper_task,
                }
            except Exception as exc:
                raise RuntimeError(
                    f"Whisper transcription failed ({exc}). "
                    "Ensure Whisper weights are cached/downloadable and audio format is valid, "
                    "or use /api/ingest/voice-text transcript fallback."
                ) from exc

        # 2. Optional openai-whisper fallback
        if importlib.util.find_spec("whisper") is not None:
            try:
                import whisper  # type: ignore

                model = whisper.load_model(settings.whisper_model)
                ow_kwargs: dict[str, Any] = {"task": whisper_task, "language": whisper_lang}
                if whisper_lang == "ta":
                    ow_kwargs["initial_prompt"] = (
                        ENGLISH_TRANSLATE_PROMPT if whisper_task == "translate" else TAMIL_INITIAL_PROMPT
                    )
                res = model.transcribe(tmp_path, **ow_kwargs)
                return {
                    "transcript": str(res.get("text") or "").strip(),
                    "engine": f"openai-whisper:{settings.whisper_model}",
                    "language": "en" if whisper_task == "translate" else whisper_lang,
                    "source_language": whisper_lang,
                    "task": whisper_task,
                }
            except Exception as exc:
                raise RuntimeError(f"openai-whisper transcription failed: {exc}") from exc

        raise RuntimeError(
            "No Whisper engine installed. Install faster-whisper or use /api/ingest/voice-text."
        )
    finally:
        for p in (tmp_path, wav_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
