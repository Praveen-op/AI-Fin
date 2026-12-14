# FinTrack AI

Smart Personal Finance Tracker built with FastAPI, MongoDB (with `USE_MOCK_DB=true` in-memory support), vanilla HTML/CSS/JavaScript + Canvas charts, OCRia-nano 1.5 + LiteParse, Whisper (`faster-whisper`), and a deterministic Python rule-based classifier.

## Unified Transaction Pipeline

Every channel (`manual`, `ocr`, `voice`) flows through the same 4-stage pipeline in `backend/app/services/`:

1. **Stage 1 (`extractor.py`)**: Normalizes `item`, `amount`, `merchant`, `date`, `description`, `type`, spoken number phrases, and relative dates (`today`, `yesterday`, `last Friday`, etc.).
2. **Stage 2 (`classifier.py`)**: Deterministic classification precedence:
   `override -> user merchant map -> user rules -> default merchants -> keyword rules -> fallback`.
3. **Stage 3 (`validator.py`)**: Validates positive amounts and ISO dates (`YYYY-MM-DD`) and flags duplicate matches (`±1 day` with matching amount, type, and merchant).
4. **Stage 4 (`orchestrator.py`)**: Persists clean manual entries or queues drafts in `pending_confirmations` for review, inline editing, merchant mapping learning, approve/reject, and batch approve-all.

## Quick Start (In-Memory Mock DB)

From `backend/`:

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

## Full Local Environment Activation

1. Copy `.env.example` to `.env` and set `SECRET_KEY`, `USE_MOCK_DB=false`, and `MONGODB_URI=mongodb://localhost:27017`.
2. Ensure MongoDB Server is running on port `27017`.
3. Enable native OCRia-nano 1.5 inference:
   ```powershell
   pip install liteparse
   lit models pull ocria-nano
   ```
4. Enable Whisper audio decoding: ensure `faster-whisper` weights can be loaded/downloaded and `ffmpeg` is available if needed for browser audio codecs.

## Verification

Run the end-to-end test suite from `backend/`:

```powershell
python tests/test_end_to_end.py
```
