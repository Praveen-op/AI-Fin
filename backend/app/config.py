"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT_DIR / "frontend"

# Load .env from project root or backend directory if present
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "FinTrack AI")
    env: str = os.getenv("ENV", "development")
    secret_key: str = os.getenv("SECRET_KEY", "fintrack-dev-secret-key-change-me")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))

    mongodb_uri: str = (
        os.getenv("MONGODB_URI")
        or os.getenv("MONGO_URI")
        or os.getenv("MONGODB_URL")
        or os.getenv("MONGO_URL")
        or "mongodb://localhost:27017"
    )
    mongodb_db: str = os.getenv("MONGODB_DB", "fintrack_ai")
    use_mock_db: bool = _parse_bool(
        os.getenv("USE_MOCK_DB"),
        default=not (mongodb_uri.startswith("mongodb+srv://")),
    )

    ocr_model: str = os.getenv("OCR_MODEL", "ocria-nano-1.5")
    whisper_model: str = os.getenv("WHISPER_MODEL", "base")
    whisper_device: str = os.getenv("WHISPER_DEVICE", "cpu")
    whisper_compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    ollama_timeout_seconds: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))

    # Remote Qwen FastAPI Proxy (e.g., Google Colab + Ollama + ngrok with Bearer auth)
    qwen_api_url: str = (
        os.getenv("QWEN_API_URL")
        or os.getenv("COLAB_API_URL")
        or ""
    ).strip()
    qwen_api_key: str = (
        os.getenv("QWEN_API_KEY")
        or os.getenv("COLAB_API_KEY")
        or os.getenv("QWEN_BEARER_TOKEN")
        or os.getenv("API_KEY")
        or ""
    ).strip()

    cors_origins: str = os.getenv("CORS_ORIGINS", "*")


settings = Settings()
