"""Milestone 4: OCR service supporting LiteParse + OCRia-nano 1.5 with local fallbacks."""

from __future__ import annotations

import importlib.util
import io
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import settings


def get_ocr_engine_status() -> dict[str, Any]:
    """Report availability of LiteParse, OCRia-nano 1.5, and fallback extractors."""
    has_liteparse_pkg = importlib.util.find_spec("liteparse") is not None
    has_lit_cli = shutil.which("lit") is not None
    has_tesseract = shutil.which("tesseract") is not None
    return {
        "configured_model": settings.ocr_model,
        "liteparse_installed": has_liteparse_pkg,
        "lit_cli_available": has_lit_cli,
        "tesseract_available": has_tesseract,
        "native_ocria_ready": has_liteparse_pkg or has_lit_cli,
        "fallback_ready": True,
        "install_hint": "pip install liteparse && lit models pull ocria-nano",
    }


def _decode_pdf_hex_to_unicode(hex_str: str) -> str:
    """Decode a PDF hex Unicode string (UTF-16BE or 1-byte) into Python str."""
    clean = re.sub(r"\s+", "", hex_str)
    if not clean:
        return ""
    if len(clean) % 2 == 1:
        clean += "0"
    raw = bytes.fromhex(clean)
    if len(raw) >= 2 and len(raw) % 2 == 0:
        try:
            # ToUnicode CMap targets are UTF-16BE
            decoded = raw.decode("utf-16-be")
            if decoded and all(ord(c) >= 9 for c in decoded):
                return decoded
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1", errors="ignore")


def _parse_tounicode_cmaps(blobs: list[bytes]) -> dict[bytes, str]:
    """Extract glyph->Unicode mappings from PDF ToUnicode CMap streams."""
    cmap: dict[bytes, str] = {}
    for blob in blobs:
        if b"beginbfchar" not in blob and b"beginbfrange" not in blob:
            continue
        text = blob.decode("latin-1", errors="ignore")

        for block in re.findall(r"beginbfchar(.*?)endbfchar", text, flags=re.DOTALL):
            for src_hex, dst_hex in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
                try:
                    src_bytes = bytes.fromhex(src_hex)
                    cmap[src_bytes] = _decode_pdf_hex_to_unicode(dst_hex)
                except ValueError:
                    pass

        for block in re.findall(r"beginbfrange(.*?)endbfrange", text, flags=re.DOTALL):
            for line in block.splitlines():
                m = re.match(
                    r"\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                    line,
                )
                if m:
                    start_i = int(m.group(1), 16)
                    end_i = int(m.group(2), 16)
                    dst_i = int(m.group(3), 16)
                    byte_len = max(1, len(m.group(1)) // 2)
                    if end_i - start_i <= 512:
                        for offset in range(end_i - start_i + 1):
                            src_b = (start_i + offset).to_bytes(byte_len, "big")
                            cmap[src_b] = chr(dst_i + offset)
                else:
                    m_arr = re.match(
                        r"\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]",
                        line,
                    )
                    if m_arr:
                        start_i = int(m_arr.group(1), 16)
                        end_i = int(m_arr.group(2), 16)
                        byte_len = max(1, len(m_arr.group(1)) // 2)
                        targets = re.findall(r"<([0-9A-Fa-f]+)>", m_arr.group(3))
                        for offset, dst_hex in enumerate(targets[: end_i - start_i + 1]):
                            src_b = (start_i + offset).to_bytes(byte_len, "big")
                            cmap[src_b] = _decode_pdf_hex_to_unicode(dst_hex)
    return cmap


def _unescape_pdf_literal(raw: bytes) -> str:
    """Decode a PDF literal string (...) handling escapes."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            if nxt == ord("n"):
                out.append(0x0A)
                i += 2
            elif nxt == ord("r"):
                out.append(0x0D)
                i += 2
            elif nxt == ord("t"):
                out.append(0x09)
                i += 2
            elif nxt in (ord("("), ord(")"), 0x5C):
                out.append(nxt)
                i += 2
            elif ord("0") <= nxt <= ord("7"):
                oct_digits = raw[i + 1 : i + 4]
                m = re.match(rb"[0-7]{1,3}", oct_digits)
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                else:
                    i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return out.decode("latin-1", errors="ignore")


def _decode_pdf_hex_token(hex_bytes: bytes, cmap: dict[bytes, str]) -> str:
    """Decode a PDF <hex> text operand using ToUnicode CMap or printable ASCII/UTF-16BE."""
    clean = re.sub(rb"\s+", b"", hex_bytes).decode("ascii", errors="ignore")
    if not clean:
        return ""
    if len(clean) % 2 == 1:
        clean += "0"
    try:
        raw = bytes.fromhex(clean)
    except ValueError:
        return ""

    if cmap:
        # Try 2-byte glyph codes first if lengths match, then 1-byte
        key_lens = sorted({len(k) for k in cmap}, reverse=True)
        out_chars: list[str] = []
        idx = 0
        matched_any = False
        while idx < len(raw):
            hit = False
            for klen in key_lens:
                chunk = raw[idx : idx + klen]
                if len(chunk) == klen and chunk in cmap:
                    out_chars.append(cmap[chunk])
                    idx += klen
                    hit = True
                    matched_any = True
                    break
            if not hit:
                idx += 1
        if matched_any:
            return "".join(out_chars)

    # Fallback: UTF-16BE or readable ASCII
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    ascii_chars = [chr(b) for b in raw if 32 <= b <= 126]
    if len(ascii_chars) >= max(1, len(raw) // 2):
        return "".join(ascii_chars)
    if len(raw) % 2 == 0:
        try:
            u16 = raw.decode("utf-16-be")
            if all(32 <= ord(c) <= 126 or c.isspace() for c in u16):
                return u16
        except UnicodeDecodeError:
            pass
    return ""


def _extract_text_from_content_stream(blob: bytes, cmap: dict[bytes, str]) -> list[str]:
    """Extract readable lines from a PDF content stream (Tj, TJ, ', \", Td, Tm, T*)."""
    # Only scan blobs that look like PDF page content (contain BT/ET or Tj/TJ)
    if b"Tj" not in blob and b"TJ" not in blob:
        return []

    lines: list[str] = []
    current_parts: list[str] = []

    def flush_line() -> None:
        joined = "".join(current_parts).strip()
        if joined:
            lines.append(joined)
        current_parts.clear()

    # Tokenize BT..ET blocks or full stream for text operators
    # Capture literal strings (...), hex strings <...>, or TJ arrays [...]
    token_pat = re.compile(
        rb"(\[(?:[^\[\]]|\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>)*\]\s*TJ)"
        rb"|(\((?:\\.|[^\\()])*\)\s*(?:Tj|'|\"|\b))"
        rb"|(<[0-9A-Fa-f\s]+>\s*(?:Tj|'|\"|\b))"
        rb"|((?:\b(?:Td|TD|Tm|ET)\b|T\*))"
    )

    for m in token_pat.finditer(blob):
        tj_arr, lit_op, hex_op, pos_op = m.groups()
        if tj_arr:
            # Extract all (...) and <...> inside [...] TJ
            inner = tj_arr.rsplit(b"]", 1)[0]
            for item_m in re.finditer(rb"(\((?:\\.|[^\\()])*\))|(<[0-9A-Fa-f\s]+>)|(-?\d+(?:\.\d+)?)", inner):
                l_tok, h_tok, kern = item_m.groups()
                if l_tok:
                    current_parts.append(_unescape_pdf_literal(l_tok[1:-1]))
                elif h_tok:
                    current_parts.append(_decode_pdf_hex_token(h_tok[1:-1], cmap))
                elif kern:
                    try:
                        if float(kern) < -180:
                            current_parts.append(" ")
                    except ValueError:
                        pass
        elif lit_op and (lit_op.endswith(b"Tj") or lit_op.endswith(b"'") or lit_op.endswith(b'"')):
            lit_body = lit_op[: lit_op.rfind(b")") + 1][1:-1]
            current_parts.append(_unescape_pdf_literal(lit_body))
            if lit_op.endswith((b"'", b'"')):
                flush_line()
        elif hex_op and (hex_op.endswith(b"Tj") or hex_op.endswith(b"'") or hex_op.endswith(b'"')):
            hex_body = hex_op[1 : hex_op.rfind(b">")]
            current_parts.append(_decode_pdf_hex_token(hex_body, cmap))
            if hex_op.endswith((b"'", b'"')):
                flush_line()
        elif pos_op:
            if pos_op in (b"T*", b"ET"):
                flush_line()
            elif pos_op in (b"Td", b"TD", b"Tm"):
                # New positioning typically starts a new visual word/line
                if current_parts and not current_parts[-1].endswith(" "):
                    current_parts.append("\n")

    flush_line()
    # Normalize internal newlines into clean non-empty lines
    cleaned: list[str] = []
    for line in lines:
        for sub in line.splitlines():
            s = re.sub(r"\s+", " ", sub).strip()
            if s:
                cleaned.append(s)
    return cleaned


def _extract_pdf_text_fallback(data: bytes) -> str:
    """Pure-Python PDF text extractor supporting FlateDecode, TJ arrays, and ToUnicode CMaps."""
    if importlib.util.find_spec("pypdf") is not None:
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
            if text:
                return text
        except Exception:
            pass

    decompressed_blobs: list[bytes] = []
    streams = re.findall(rb"stream\s*?\r?\n(.*?)\s*?endstream", data, flags=re.DOTALL)
    for s in streams:
        try:
            decompressed_blobs.append(zlib.decompress(s))
        except Exception:
            decompressed_blobs.append(s)

    if not decompressed_blobs:
        decompressed_blobs = [data]

    cmap = _parse_tounicode_cmaps(decompressed_blobs)
    extracted_lines: list[str] = []
    for blob in decompressed_blobs:
        extracted_lines.extend(_extract_text_from_content_stream(blob, cmap))

    return "\n".join(extracted_lines).strip()


def _extract_image_metadata_fallback(data: bytes, filename: str) -> tuple[str, dict[str, Any]]:
    """Inspect image dimensions and embedded text metadata (PNG text chunks / EXIF)."""
    meta: dict[str, Any] = {"filename": filename}
    extracted_lines: list[str] = []
    try:
        with Image.open(io.BytesIO(data)) as img:
            meta["format"] = img.format
            meta["size"] = list(img.size)
            info = img.info or {}
            for key in ("Description", "Comment", "receipt_text", "ocr_text", "Title", "Software"):
                val = info.get(key)
                if isinstance(val, str) and val.strip():
                    extracted_lines.append(val.strip())
            exif = img.getexif()
            if exif:
                for tag_id in (270, 37510):  # ImageDescription, UserComment
                    val = exif.get(tag_id)
                    if isinstance(val, bytes):
                        val = val.decode("utf-8", errors="ignore")
                    if isinstance(val, str) and val.strip():
                        extracted_lines.append(val.strip("\x00 "))
    except Exception as exc:
        meta["image_error"] = str(exc)

    return "\n".join(extracted_lines).strip(), meta


def _try_liteparse(file_path: str) -> str | None:
    """Attempt extraction via liteparse Python API or `lit` CLI."""
    if importlib.util.find_spec("liteparse") is not None:
        try:
            import liteparse  # type: ignore

            if hasattr(liteparse, "LiteParse"):
                parser = liteparse.LiteParse(model=settings.ocr_model)
                res = parser.parse(file_path)
                if isinstance(res, str) and res.strip():
                    return res.strip()
                if hasattr(res, "markdown") and res.markdown:
                    return str(res.markdown).strip()
                if hasattr(res, "text") and res.text:
                    return str(res.text).strip()
            if hasattr(liteparse, "parse"):
                res = liteparse.parse(file_path)
                if isinstance(res, str) and res.strip():
                    return res.strip()
        except Exception:
            pass

    lit_bin = shutil.which("lit")
    if lit_bin:
        try:
            proc = subprocess.run(
                [lit_bin, "parse", file_path, "--model", settings.ocr_model],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            pass

    return None


async def extract_receipt_text(file_bytes: bytes, filename: str, content_type: str = "") -> dict[str, Any]:
    """
    Extract receipt Markdown/text from an uploaded image, PDF, or text file.
    Uses LiteParse + OCRia-nano 1.5 when installed, with graceful local fallbacks.
    """
    ext = Path(filename or "").suffix.lower()

    # Plain text / markdown receipt uploads
    if ext in {".txt", ".md", ".csv", ".json"} or content_type.startswith("text/"):
        text = file_bytes.decode("utf-8", errors="replace").strip()
        return {
            "text": text,
            "engine": "plain-text",
            "needs_ocr_review": False,
            "metadata": {"filename": filename, "bytes": len(file_bytes)},
        }

    # Try native LiteParse + OCRia-nano 1.5 via temp file
    suffix = ext if ext else ".bin"
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        native_text = _try_liteparse(tmp_path)
        if native_text:
            return {
                "text": native_text,
                "engine": f"liteparse:{settings.ocr_model}",
                "needs_ocr_review": False,
                "metadata": {"filename": filename, "bytes": len(file_bytes)},
            }

        # Optional tesseract fallback for images if installed
        if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"} and shutil.which("tesseract"):
            try:
                proc = subprocess.run(
                    ["tesseract", tmp_path, "stdout"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return {
                        "text": proc.stdout.strip(),
                        "engine": "tesseract-fallback",
                        "needs_ocr_review": False,
                        "metadata": {"filename": filename, "bytes": len(file_bytes)},
                    }
            except Exception:
                pass
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # PDF fallback
    if ext == ".pdf" or content_type == "application/pdf":
        pdf_text = _extract_pdf_text_fallback(file_bytes)
        if pdf_text:
            return {
                "text": pdf_text,
                "engine": "pdf-stream-fallback",
                "needs_ocr_review": False,
                "metadata": {"filename": filename, "bytes": len(file_bytes)},
            }

    # Image metadata fallback
    img_text, img_meta = _extract_image_metadata_fallback(file_bytes, filename)
    img_meta["bytes"] = len(file_bytes)
    if img_text:
        return {
            "text": img_text,
            "engine": "image-metadata-fallback",
            "needs_ocr_review": False,
            "metadata": img_meta,
        }

    # Final fallback: do NOT inject numbers like "1.5" into extracted text so amount stays 0.0
    stem = Path(filename or "receipt").stem.replace("_", " ").replace("-", " ").strip()
    img_meta["ocr_note"] = (
        "No readable text layer found in file and OCRia-nano / LiteParse is not installed. "
        "Please enter amount and merchant manually or paste receipt text."
    )
    return {
        "text": "",
        "engine": "metadata-placeholder",
        "needs_ocr_review": True,
        "fallback_item": stem or "Uploaded receipt",
        "metadata": img_meta,
    }
