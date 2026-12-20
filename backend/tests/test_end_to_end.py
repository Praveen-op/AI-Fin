"""End-to-end verification suite covering Milestones 1-7 of FinTrack AI."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from urllib3.filepost import encode_multipart_formdata

# Ensure mock DB is enabled before importing app modules
os.environ["USE_MOCK_DB"] = "true"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import db_manager  # noqa: E402
from app.main import app  # noqa: E402


class ASGIResponse:
    def __init__(self, status_code: int, headers: dict[str, str], body: bytes) -> None:
        self.status_code = status_code
        self.headers = headers
        self.content = body

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class MiniASGIClient:
    """Dependency-free ASGI client for FastAPI integration tests."""

    def __init__(self, asgi_app: Any) -> None:
        self.app = asgi_app

    async def _call(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        data: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> ASGIResponse:
        parsed = urlsplit(url)
        query_str = parsed.query
        if params:
            extra = urlencode({k: v for k, v in params.items() if v is not None})
            query_str = f"{query_str}&{extra}" if query_str else extra

        req_headers = {k.lower(): v for k, v in (headers or {}).items()}
        body = b""
        if files or data:
            fields: list[tuple[str, Any]] = []
            for k, v in (data or {}).items():
                fields.append((k, str(v)))
            for field_name, (fname, fbytes, ctype) in (files or {}).items():
                fields.append((field_name, (fname, fbytes, ctype)))
            body, content_type = encode_multipart_formdata(fields)
            req_headers["content-type"] = content_type
        elif json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("content-type", "application/json")

        req_headers["content-length"] = str(len(body))
        raw_headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in req_headers.items()]

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path,
            "raw_path": parsed.path.encode("ascii"),
            "query_string": query_str.encode("latin-1"),
            "headers": raw_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        sent_body = False
        done_event = asyncio.Event()
        status_code = 500
        resp_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def receive() -> dict[str, Any]:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            await done_event.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status_code, resp_headers
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers = {
                    k.decode("latin-1").lower(): v.decode("latin-1")
                    for k, v in message.get("headers", [])
                }
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    done_event.set()

        await self.app(scope, receive, send)
        return ASGIResponse(status_code, resp_headers, b"".join(chunks))

    def request(self, method: str, url: str, **kwargs: Any) -> ASGIResponse:
        return asyncio.run(self._call(method, url, **kwargs))

    def get(self, url: str, **kwargs: Any) -> ASGIResponse:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> ASGIResponse:
        return self.request("POST", url, **kwargs)

    def patch(self, url: str, **kwargs: Any) -> ASGIResponse:
        return self.request("PATCH", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> ASGIResponse:
        return self.request("DELETE", url, **kwargs)


class FinTrackEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        db_manager.reset_mock()
        self.client = MiniASGIClient(app)

    def _register_and_headers(self, email: str = "alex@fintrack.ai") -> dict[str, str]:
        resp = self.client.post(
            "/api/auth/register",
            json_body={"email": email, "password": "Password123!", "name": "Alex Morgan"},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        token = resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    def test_01_auth_and_core_transactions_crud_csv(self) -> None:
        # Health & static SPA checks
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["db_mode"], "mock")

        spa = self.client.get("/")
        self.assertEqual(spa.status_code, 200)
        self.assertIn("FinTrack AI", spa.text)

        # Register, duplicate conflict, login, me
        headers = self._register_and_headers("milestone1@example.com")
        dup = self.client.post(
            "/api/auth/register",
            json_body={"email": "milestone1@example.com", "password": "Password123!", "name": "Dup"},
        )
        self.assertEqual(dup.status_code, 409)

        login = self.client.post(
            "/api/auth/login",
            json_body={"email": "milestone1@example.com", "password": "Password123!"},
        )
        self.assertEqual(login.status_code, 200)

        me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "milestone1@example.com")
        self.assertEqual(me.json()["currency"], "USD")

        # Update currency setting (INR, EUR, USD)
        for cur in ("INR", "EUR", "USD"):
            upd = self.client.patch(
                "/api/auth/settings",
                headers=headers,
                json_body={"currency": cur},
            )
            self.assertEqual(upd.status_code, 200, upd.text)
            self.assertEqual(upd.json()["currency"], cur)

        bad_cur = self.client.patch(
            "/api/auth/settings",
            headers=headers,
            json_body={"currency": "XYZ"},
        )
        self.assertEqual(bad_cur.status_code, 422)

        # Manual ingest: income and expense
        today_iso = date.today().isoformat()
        inc = self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={
                "type": "income",
                "amount": 5000,
                "merchant": "Acme Corp",
                "item": "Monthly Salary",
                "date": today_iso,
            },
        )
        self.assertEqual(inc.status_code, 200, inc.text)
        self.assertEqual(inc.json()["status"], "confirmed")
        self.assertEqual(inc.json()["transaction"]["category"], "Salary & Income")

        exp = self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={
                "type": "expense",
                "amount": 12.75,
                "merchant": "Starbucks",
                "item": "Iced Oat Latte",
                "date": today_iso,
            },
        )
        self.assertEqual(exp.status_code, 200, exp.text)
        tx_id = exp.json()["transaction"]["id"]
        self.assertEqual(exp.json()["transaction"]["category"], "Food & Dining")

        # Search, patch, CSV export, delete
        listed = self.client.get("/api/transactions", headers=headers, params={"q": "Starbucks"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["total"], 1)

        patched = self.client.patch(
            f"/api/transactions/{tx_id}",
            headers=headers,
            json_body={"amount": 14.25, "description": "Added croissant"},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["amount"], 14.25)

        csv_resp = self.client.get("/api/transactions/export/csv", headers=headers)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("Starbucks", csv_resp.text)
        self.assertIn("14.25", csv_resp.text)

        deleted = self.client.delete(f"/api/transactions/{tx_id}", headers=headers)
        self.assertEqual(deleted.status_code, 200)
        after_del = self.client.get("/api/transactions", headers=headers)
        self.assertEqual(after_del.json()["total"], 1)

    def test_02_classification_precedence_and_rules(self) -> None:
        headers = self._register_and_headers("classifier@example.com")

        # 1. Default merchant classification
        r1 = self.client.post(
            "/api/categories/test",
            headers=headers,
            json_body={"merchant": "Whole Foods Market", "item": "Produce", "type": "expense"},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["classification"]["category"], "Groceries")
        self.assertEqual(r1.json()["classification"]["classification_source"], "default_merchant")

        # 2. User custom regex rule overrides default keyword/fallback
        rule_res = self.client.post(
            "/api/categories/rules",
            headers=headers,
            json_body={
                "name": "Cloud Hosting",
                "pattern": r"aws|digitalocean|cloudflare",
                "is_regex": True,
                "match_field": "all",
                "category": "Shopping",
                "subcategory": "Electronics",
                "priority": 10,
            },
        )
        self.assertEqual(rule_res.status_code, 201)

        r2 = self.client.post(
            "/api/categories/test",
            headers=headers,
            json_body={"text": "Paid $29.00 at DigitalOcean for server", "type": "expense"},
        )
        self.assertEqual(r2.json()["classification"]["classification_source"], "user_rule")
        self.assertEqual(r2.json()["classification"]["category"], "Shopping")

        # 3. User merchant mapping takes precedence over user rule
        map_res = self.client.post(
            "/api/categories/merchants",
            headers=headers,
            json_body={
                "merchant": "DigitalOcean",
                "category": "Education",
                "subcategory": "Courses & Tuition",
            },
        )
        self.assertEqual(map_res.status_code, 201)

        r3 = self.client.post(
            "/api/categories/test",
            headers=headers,
            json_body={"merchant": "DigitalOcean", "item": "Lab server", "type": "expense"},
        )
        self.assertEqual(r3.json()["classification"]["classification_source"], "user_merchant_map")
        self.assertEqual(r3.json()["classification"]["category"], "Education")

        # 4. Explicit override beats everything
        r4 = self.client.post(
            "/api/categories/test",
            headers=headers,
            json_body={
                "merchant": "DigitalOcean",
                "category_override": "Entertainment",
                "type": "expense",
            },
        )
        self.assertEqual(r4.json()["classification"]["classification_source"], "override")
        self.assertEqual(r4.json()["classification"]["category"], "Entertainment")

    def test_03_ocr_voice_extraction_and_duplicate_detection(self) -> None:
        headers = self._register_and_headers("pipeline@example.com")
        today_iso = date.today().isoformat()
        yesterday_iso = (date.today() - timedelta(days=1)).isoformat()

        # Seed existing transaction to trigger ±1 day duplicate detection
        seed = self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={
                "type": "expense",
                "amount": 25.50,
                "merchant": "Trader Joes",
                "item": "Groceries",
                "date": today_iso,
            },
        )
        self.assertEqual(seed.status_code, 200)

        # Voice transcript with spoken number + relative date matching existing tx
        voice = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={
                "text": "Spent twenty five dollars and fifty cents at Trader Joes for groceries yesterday"
            },
        )
        self.assertEqual(voice.status_code, 200, voice.text)
        conf = voice.json()["confirmation"]
        self.assertEqual(conf["amount"], 25.50)
        self.assertEqual(conf["date"], yesterday_iso)
        self.assertEqual(conf["category"], "Groceries")
        self.assertEqual(len(conf["duplicates"]), 1)

        # Voice transcript with "Add Carrot for 500 Rupees"
        voice_rupees = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "Add Carrot for 500 Rupees"},
        )
        self.assertEqual(voice_rupees.status_code, 200, voice_rupees.text)
        vr_conf = voice_rupees.json()["confirmation"]
        self.assertEqual(vr_conf["amount"], 500.0)
        self.assertEqual(vr_conf["item"], "Carrot")
        self.assertEqual(vr_conf["category"], "Groceries")
        self.assertEqual(vr_conf["subcategory"], "Products & Fresh")

        # OCR file upload (receipt text file)
        receipt_bytes = (
            f"Blue Bottle Coffee\nMatcha Latte 6.50\nScone 4.25\nTotal: $10.75\nDate: {today_iso}\n"
        ).encode("utf-8")
        ocr = self.client.post(
            "/api/ingest/ocr",
            headers=headers,
            files={"file": ("receipt.txt", receipt_bytes, "text/plain")},
        )
        self.assertEqual(ocr.status_code, 200, ocr.text)
        ocr_conf = ocr.json()["confirmation"]
        self.assertEqual(ocr_conf["amount"], 10.75)
        self.assertEqual(ocr_conf["merchant"], "Blue Bottle Coffee")
        self.assertEqual(ocr_conf["category"], "Food & Dining")

        # Common require_confirmation=False posts Voice & OCR directly to transactions
        voice_direct = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "Paid 80 rupees for coffee today", "require_confirmation": False},
        )
        self.assertEqual(voice_direct.status_code, 200)
        self.assertEqual(voice_direct.json()["status"], "confirmed")
        self.assertEqual(voice_direct.json()["transaction"]["amount"], 80.0)

        ocr_direct = self.client.post(
            "/api/ingest/ocr-text",
            headers=headers,
            json_body={"text": f"Starbucks\nLatte 5.50\nTotal: $5.50\nDate: {today_iso}", "require_confirmation": False},
        )
        self.assertEqual(ocr_direct.status_code, 200)
        self.assertEqual(ocr_direct.json()["status"], "confirmed")
        self.assertEqual(ocr_direct.json()["transaction"]["amount"], 5.50)

    def test_04_confirmation_workflow_and_dashboard_budgets(self) -> None:
        headers = self._register_and_headers("analytics@example.com")
        today_iso = date.today().isoformat()
        current_month = today_iso[:7]

        # Income transaction
        self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={
                "type": "income",
                "amount": 2000.0,
                "merchant": "Client Studio",
                "item": "Freelance Design",
                "date": today_iso,
            },
        )

        # Two pending drafts via OCR text & Voice text
        d1 = self.client.post(
            "/api/ingest/ocr-text",
            headers=headers,
            json_body={"text": f"Merchant: Local Roasters\nEspresso\nTotal: $120.00\nDate: {today_iso}"},
        ).json()["confirmation"]

        d2 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": f"Paid 450 dollars at Whole Foods for groceries on {today_iso}"},
        ).json()["confirmation"]

        d3 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": f"Accidental duplicate entry 10 dollars at Uber on {today_iso}"},
        ).json()["confirmation"]

        # Reject d3
        rej = self.client.post(f"/api/confirmations/{d3['id']}/reject", headers=headers)
        self.assertEqual(rej.status_code, 200)

        # Approve d1 with inline edit & auto-saved merchant mapping
        app1 = self.client.post(
            f"/api/confirmations/{d1['id']}/approve",
            headers=headers,
            json_body={
                "category": "Food & Dining",
                "subcategory": "Coffee & Tea",
                "save_merchant_mapping": True,
            },
        )
        self.assertEqual(app1.status_code, 200)
        self.assertIsNotNone(app1.json()["learned_mapping"])

        # Verify merchant mapping persisted
        maps = self.client.get("/api/categories/merchants", headers=headers).json()
        self.assertTrue(any(m["merchant_key"] == "local roasters" for m in maps))

        # Batch approve remaining (d2)
        app_all = self.client.post("/api/confirmations/approve-all", headers=headers)
        self.assertEqual(app_all.status_code, 200)
        self.assertEqual(app_all.json()["approved_count"], 1)

        # Set budgets: Food & Dining ($100 -> exceeded since $120 spent), Groceries ($500 -> warning at 90%), Travel ($500 -> healthy at 0%)
        self.client.post(
            "/api/analytics/budgets",
            headers=headers,
            json_body={"category": "Food & Dining", "monthly_limit": 100.0},
        )
        self.client.post(
            "/api/analytics/budgets",
            headers=headers,
            json_body={"category": "Groceries", "monthly_limit": 500.0},
        )
        self.client.post(
            "/api/analytics/budgets",
            headers=headers,
            json_body={"category": "Travel", "monthly_limit": 500.0},
        )

        dash = self.client.get(
            "/api/analytics/dashboard", headers=headers, params={"month": current_month}
        )
        self.assertEqual(dash.status_code, 200, dash.text)
        body = dash.json()
        self.assertEqual(body["kpis"]["monthly_income"], 2000.0)
        self.assertEqual(body["kpis"]["monthly_expense"], 570.0)
        self.assertEqual(body["kpis"]["net_savings"], 1430.0)
        self.assertEqual(body["kpis"]["savings_rate"], 71.5)
        self.assertEqual(body["kpis"]["pending_confirmations"], 0)

        budgets_by_cat = {b["category"]: b["status"] for b in body["budgets"]}
        self.assertEqual(budgets_by_cat["Food & Dining"], "exceeded")
        self.assertEqual(budgets_by_cat["Groceries"], "warning")
        self.assertEqual(budgets_by_cat["Travel"], "healthy")

    def test_05_pdf_tounicode_and_invoice_extraction(self) -> None:
        import io
        import zlib
        from PIL import Image

        headers = self._register_and_headers("invoice_pdf@example.com")

        # 1. Build a compressed PDF with TJ arrays and ToUnicode CMap hex encoding
        cmap_stream = (
            b"beginbfchar\n"
            b"<0001> <0049>\n"  # I
            b"<0002> <004E>\n"  # N
            b"<0003> <0056>\n"  # V
            b"<0004> <004F>\n"  # O
            b"<0005> <0043>\n"  # C
            b"<0006> <0045>\n"  # E
            b"<0007> <0054>\n"  # T
            b"<0008> <0041>\n"  # A
            b"<0009> <004C>\n"  # L
            b"endbfchar\n"
        )
        content_stream = (
            b"BT\n"
            b"[(Invoice)] TJ T*\n"
            b"(DATE OF ISSUE) Tj T*\n"
            b"(13/12/2026) Tj T*\n"
            b"(PURCHASE ORDER) Tj T*\n"
            b"(carrot) Tj T*\n"
            b"<0001000200030004000100050006> Tj ( ) Tj <00070004000700080009> Tj T*\n"
            b"(444) Tj T*\n"
            b"ET\n"
        )
        z_cmap = zlib.compress(cmap_stream)
        z_content = zlib.compress(content_stream)
        pdf_bytes = (
            b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(z_cmap)).encode() + b" >>\nstream\n"
            + z_cmap + b"\nendstream\nendobj\n"
            b"2 0 obj\n<< /Length " + str(len(z_content)).encode() + b" >>\nstream\n"
            + z_content + b"\nendstream\nendobj\n%%EOF"
        )

        ocr_pdf = self.client.post(
            "/api/ingest/ocr",
            headers=headers,
            files={"file": ("Invoice.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(ocr_pdf.status_code, 200, ocr_pdf.text)
        conf = ocr_pdf.json()["confirmation"]
        self.assertEqual(ocr_pdf.json()["engine"], "pdf-stream-fallback")
        self.assertEqual(conf["amount"], 444.0)
        self.assertEqual(conf["date"], "2026-12-13")
        self.assertEqual(conf["item"].lower(), "carrot")
        self.assertEqual(conf["merchant"], "")
        self.assertEqual(conf["category"], "Groceries")

        # 1b. Verify exact single-line PDF layout from screenshot
        ocr_single = self.client.post(
            "/api/ingest/ocr-text",
            headers=headers,
            json_body={
                "text": (
                    "Invoice INVOICE NUMBER DATE OF ISSUE DUE DATE BILLED TO FROM PURCHASE ORDER "
                    "1234 13/12/2026 28/12/2026 carrot Description Unit cost QTY Amount 222 2 444 "
                    "SUBTOTAL (TAX RATE) TAX SHIPPING INVOICE TOTAL 444 0 % 0 0 444"
                )
            },
        )
        self.assertEqual(ocr_single.status_code, 200)
        s_conf = ocr_single.json()["confirmation"]
        self.assertEqual(s_conf["amount"], 444.0)
        self.assertEqual(s_conf["merchant"], "")
        self.assertEqual(s_conf["item"].lower(), "carrot")
        self.assertEqual(s_conf["date"], "2026-12-13")
        self.assertEqual(s_conf["category"], "Groceries")

        # 2. Blank image without OCRia-nano must NOT parse "1.5" from version text
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), color=(255, 255, 255)).save(buf, format="PNG")
        ocr_img = self.client.post(
            "/api/ingest/ocr",
            headers=headers,
            files={"file": ("Invoice.png", buf.getvalue(), "image/png")},
        )
        self.assertEqual(ocr_img.status_code, 200, ocr_img.text)
        img_conf = ocr_img.json()["confirmation"]
        self.assertEqual(img_conf["amount"], 0.0)
        self.assertTrue(any("OCRia-nano" in w for w in img_conf["warnings"]))

    def test_06_tamil_and_tanglish_voice_pipeline(self) -> None:
        headers = self._register_and_headers("tamil_voice@example.com")
        yesterday_iso = (date.today() - timedelta(days=1)).isoformat()

        # 1. Tamil spoken numbers + currency + produce item
        r1 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "கேரட் ஐந்நூறு ரூபாய் வாங்கினேன்", "language": "ta"},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        c1 = r1.json()["confirmation"]
        self.assertEqual(c1["amount"], 500.0)
        self.assertEqual(c1["item"].lower(), "carrot")
        self.assertEqual(c1["type"], "expense")
        self.assertEqual(c1["category"], "Groceries")
        self.assertEqual(c1["subcategory"], "Products & Fresh")

        # 2. Tamil relative date + digits + dining keyword
        r2 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "நேற்று காபி 50 ரூபாய்", "language": "ta"},
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        c2 = r2.json()["confirmation"]
        self.assertEqual(c2["amount"], 50.0)
        self.assertEqual(c2["date"], yesterday_iso)
        self.assertEqual(c2["item"].lower(), "coffee")
        self.assertEqual(c2["category"], "Food & Dining")

        # 3. Tamil income phrase
        r3 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "சம்பளம் 50000 ரூபாய் வந்தது", "language": "ta"},
        )
        self.assertEqual(r3.status_code, 200, r3.text)
        c3 = r3.json()["confirmation"]
        self.assertEqual(c3["type"], "income")
        self.assertEqual(c3["amount"], 50000.0)
        self.assertEqual(c3["category"], "Salary & Income")

        # 4. Tanglish phrase
        r4 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={"text": "Auto 150 rubai nethu", "language": "ta"},
        )
        self.assertEqual(r4.status_code, 200, r4.text)
        c4 = r4.json()["confirmation"]
        self.assertEqual(c4["amount"], 150.0)
        self.assertEqual(c4["date"], yesterday_iso)
        self.assertEqual(c4["item"], "Auto")
        self.assertEqual(c4["category"], "Transportation")

        # 4b. Exact sentence spoken by user in Tamil via Google Speech-to-Text -> English -> Pipeline
        r5 = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={
                "text": "நான் இன்னைக்கு ஐந்நூறு ரூபாய்க்கு பீன்ஸ் வாங்கினேன்",
                "language": "ta",
                "voice_engine": "google-web-speech:ta-IN",
            },
        )
        self.assertEqual(r5.status_code, 200, r5.text)
        b5 = r5.json()
        self.assertEqual(b5["engine"], "google-web-speech:ta-IN")
        self.assertEqual(b5["source_language"], "ta")
        self.assertEqual(b5["language"], "en")
        self.assertEqual(b5["original_transcript"], "நான் இன்னைக்கு ஐந்நூறு ரூபாய்க்கு பீன்ஸ் வாங்கினேன்")
        self.assertIn("beans", b5["transcript"].lower())
        self.assertIn("500", b5["transcript"])
        c5 = b5["confirmation"]
        self.assertEqual(c5["amount"], 500.0)
        self.assertEqual(c5["item"].lower(), "beans")
        self.assertEqual(c5["category"], "Groceries")
        self.assertEqual(c5["subcategory"], "Products & Fresh")

        # 4c. Google STT formatting with ₹ symbol + separated 'க்கு': "நான் இன்னைக்கு ₹100 க்கு பீன்ஸ் வாங்கினேன்."
        r5b = self.client.post(
            "/api/ingest/voice-text",
            headers=headers,
            json_body={
                "text": "நான் இன்னைக்கு ₹100 க்கு பீன்ஸ் வாங்கினேன்.",
                "language": "ta",
                "voice_engine": "google-web-speech:ta-IN",
            },
        )
        self.assertEqual(r5b.status_code, 200, r5b.text)
        b5b = r5b.json()
        self.assertNotIn("க்கு", b5b["transcript"])
        self.assertEqual(b5b["confirmation"]["amount"], 100.0)
        self.assertEqual(b5b["confirmation"]["item"].lower(), "beans")
        self.assertEqual(b5b["confirmation"]["category"], "Groceries")

        # 5. Check engine status advertises strictly ["ta", "en"]
        engines = self.client.get("/api/ingest/engines")
        self.assertEqual(engines.status_code, 200)
        self.assertEqual(engines.json()["voice"]["supported_languages"], ["ta", "en"])

        # 6. Verify Tamil audio uses task='translate' to convert Tamil speech to English before pipeline
        from unittest.mock import MagicMock, patch
        import app.services.voice_service as vs

        fake_seg = MagicMock()
        fake_seg.text = "Today I bought beans for 500 rupees"
        fake_info = MagicMock()
        fake_info.language = "ta"
        fake_model = MagicMock()
        fake_model.transcribe.return_value = ([fake_seg], fake_info)

        with patch.object(vs, "_get_faster_whisper_model", return_value=fake_model):
            audio_resp = self.client.post(
                "/api/ingest/voice",
                headers=headers,
                data={"language": "ta"},
                files={"file": ("tamil.webm", b"RIFF0000WAVEfmt ", "audio/webm")},
            )
            called_kwargs = fake_model.transcribe.call_args.kwargs
            self.assertEqual(called_kwargs["language"], "ta")
            self.assertEqual(called_kwargs["task"], "translate")

        self.assertEqual(audio_resp.status_code, 200, audio_resp.text)
        body = audio_resp.json()
        self.assertEqual(body["task"], "translate")
        self.assertEqual(body["source_language"], "ta")
        self.assertEqual(body["language"], "en")
        c6 = body["confirmation"]
        self.assertEqual(c6["amount"], 500.0)
        self.assertEqual(c6["item"].lower(), "beans")
        self.assertEqual(c6["category"], "Groceries")

    def test_07_ai_assistant_python_and_qwen_modes(self) -> None:
        from unittest.mock import MagicMock, patch

        headers = self._register_and_headers("assistant_user@example.com")
        other_headers = self._register_and_headers("other_user@example.com")
        today_iso = date.today().isoformat()

        # Default ai_mode is qwen; switch currency to INR and test switching ai_mode -> python -> qwen
        me = self.client.get("/api/auth/me", headers=headers).json()
        self.assertEqual(me["ai_mode"], "qwen")

        upd_py = self.client.patch(
            "/api/auth/settings",
            headers=headers,
            json_body={"currency": "INR", "ai_mode": "python"},
        )
        self.assertEqual(upd_py.status_code, 200, upd_py.text)
        self.assertEqual(upd_py.json()["ai_mode"], "python")
        self.assertEqual(upd_py.json()["currency"], "INR")

        # Seed User A transactions & budget
        self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={"type": "income", "amount": 50000, "merchant": "Employer", "item": "Salary", "date": today_iso},
        )
        self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={"type": "expense", "amount": 444, "merchant": "", "item": "carrot", "category": "Groceries", "date": today_iso},
        )
        self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={"type": "expense", "amount": 200, "merchant": "", "item": "beans", "category": "Groceries", "date": today_iso},
        )
        self.client.post(
            "/api/analytics/budgets",
            headers=headers,
            json_body={"category": "Groceries", "monthly_limit": 500},
        )

        # Seed User B transaction (must never leak to User A)
        self.client.post(
            "/api/ingest/manual",
            headers=other_headers,
            json_body={"type": "expense", "amount": 9999, "merchant": "Secret", "item": "Luxury", "date": today_iso},
        )

        # 1. Option A (python mode): monthly expenses
        r_exp = self.client.post(
            "/api/assistant/ask",
            headers=headers,
            json_body={"question": "What are my expenses this month?"},
        )
        self.assertEqual(r_exp.status_code, 200, r_exp.text)
        b_exp = r_exp.json()
        self.assertEqual(b_exp["llm_engine"], "python")
        self.assertEqual(b_exp["currency"], "INR")
        self.assertIn("644.00", b_exp["reply"])
        self.assertNotIn("9,999", b_exp["reply"])

        # 2. Option A (python mode): specific item + Tamil question
        r_ta = self.client.post(
            "/api/assistant/ask",
            headers=headers,
            json_body={"question": "இந்த மாத பீன்ஸ் செலவு"},
        )
        self.assertEqual(r_ta.status_code, 200, r_ta.text)
        self.assertIn("200.00", r_ta.json()["reply"])
        self.assertIsNotNone(r_ta.json()["translated_question"])

        # 2b. Formal Tamil today query: "இன்றைக்கு நான் எவ்வளவு செலவு செய்தேன்." -> Today
        yesterday_iso = (date.today() - timedelta(days=1)).isoformat()
        self.client.post(
            "/api/ingest/manual",
            headers=headers,
            json_body={"type": "expense", "amount": 99, "merchant": "Cafe", "item": "coffee", "category": "Food & Dining", "date": yesterday_iso},
        )
        r_today_ta = self.client.post(
            "/api/assistant/ask",
            headers=headers,
            json_body={"question": "இன்றைக்கு நான் எவ்வளவு செலவு செய்தேன்."},
        )
        self.assertEqual(r_today_ta.status_code, 200, r_today_ta.text)
        bt = r_today_ta.json()
        self.assertEqual(bt["period"]["label"], "Today")
        self.assertIn("644.00", bt["reply"])
        self.assertNotIn("743", bt["reply"])

        # 2c. Highest expense intent
        r_high = self.client.post(
            "/api/assistant/ask",
            headers=headers,
            json_body={"question": "What is my highest expense this month?"},
        )
        self.assertEqual(r_high.status_code, 200)
        self.assertIn("444.00", r_high.json()["reply"])
        self.assertIn("carrot", r_high.json()["reply"].lower())

        # 3. Option A (python mode): budget status
        r_bud = self.client.post(
            "/api/assistant/ask",
            headers=headers,
            json_body={"question": "What is my budget status?"},
        )
        self.assertEqual(r_bud.status_code, 200)
        self.assertIn("Groceries", r_bud.json()["reply"])
        self.assertIn("exceeded", r_bud.json()["reply"])

        # 4. Option B (qwen mode): switch setting back to 'qwen' and mock Ollama /api/tags + /api/chat
        upd_qwen = self.client.patch(
            "/api/auth/settings",
            headers=headers,
            json_body={"ai_mode": "qwen"},
        )
        self.assertEqual(upd_qwen.json()["ai_mode"], "qwen")

        fake_tags = MagicMock()
        fake_tags.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}
        fake_tags.raise_for_status.return_value = None

        fake_chat = MagicMock()
        fake_chat.json.return_value = {
            "message": {"content": "Your Groceries spending this month is ₹644.00, exceeding your ₹500.00 budget."}
        }
        fake_chat.raise_for_status.return_value = None

        from dataclasses import replace
        import app.services.assistant_service as asvc

        local_ollama_settings = replace(asvc.settings, qwen_api_url="", qwen_api_key="")

        with patch.object(asvc, "settings", local_ollama_settings), patch(
            "app.services.assistant_service.requests.get", return_value=fake_tags
        ), patch(
            "app.services.assistant_service.requests.post", return_value=fake_chat
        ) as mock_post:
            r_qwen = self.client.post(
                "/api/assistant/ask",
                headers=headers,
                json_body={"question": "How much did I spend on Groceries this month?"},
            )
            self.assertEqual(r_qwen.status_code, 200, r_qwen.text)
            bq = r_qwen.json()
            self.assertEqual(bq["mode"], "qwen")
            self.assertEqual(bq["llm_engine"], "ollama:qwen2.5:3b")
            self.assertIn("₹644.00", bq["reply"])
            sent_payload = mock_post.call_args.kwargs["json"]
            self.assertEqual(sent_payload["model"], "qwen2.5:3b")
            self.assertIn("644.0", sent_payload["messages"][1]["content"])

        # 5. Graceful fallback to python-fallback when Ollama is unreachable
        with patch("app.services.assistant_service.requests.get", side_effect=ConnectionError("Ollama down")):
            r_fb = self.client.post(
                "/api/assistant/ask",
                headers=headers,
                json_body={"question": "What are my expenses this month?", "mode": "qwen"},
            )
            self.assertEqual(r_fb.status_code, 200, r_fb.text)
            self.assertEqual(r_fb.json()["llm_engine"], "python-fallback")
            self.assertIn("644.00", r_fb.json()["reply"])

        # 6. Assistant voice-transcribe endpoint (MediaRecorder fallback for Mic Ask)
        with patch(
            "app.routers.assistant.transcribe_audio_bytes",
            return_value={"transcript": "What are my expenses this month?", "engine": "faster-whisper:base", "language": "en"},
        ):
            vt = self.client.post(
                "/api/assistant/voice-transcribe",
                headers=headers,
                data={"language": "en"},
                files={"file": ("ask.webm", b"RIFF0000WAVEfmt ", "audio/webm")},
            )
            self.assertEqual(vt.status_code, 200, vt.text)
            self.assertEqual(vt.json()["transcript"], "What are my expenses this month?")

        # 7. Remote Colab Qwen FastAPI + ngrok proxy (/health + /api/chat {"prompt": ...} + Bearer auth)
        from dataclasses import replace
        import app.services.assistant_service as asvc

        proxy_settings = replace(
            asvc.settings,
            qwen_api_url="https://demo-colab.ngrok-free.app",
            qwen_api_key="test-bearer-secret",
        )
        fake_health = MagicMock()
        fake_health.headers = {"content-type": "application/json"}
        fake_health.json.return_value = {"status": "ok", "model": "qwen2.5:3b"}
        fake_health.raise_for_status.return_value = None

        fake_proxy_chat = MagicMock()
        fake_proxy_chat.json.return_value = {
            "model": "qwen2.5:3b",
            "response": "Today you spent ₹644.00 across 2 Groceries items.",
        }
        fake_proxy_chat.raise_for_status.return_value = None

        with patch.object(asvc, "settings", proxy_settings), patch(
            "app.services.assistant_service.requests.get", return_value=fake_health
        ) as mock_get, patch(
            "app.services.assistant_service.requests.post", return_value=fake_proxy_chat
        ) as mock_proxy_post:
            st_resp = self.client.get("/api/assistant/status", headers=headers)
            self.assertEqual(st_resp.status_code, 200)
            self.assertEqual(st_resp.json()["provider"], "colab-qwen-api")
            self.assertTrue(st_resp.json()["qwen_ready"])

            r_colab = self.client.post(
                "/api/assistant/ask",
                headers=headers,
                json_body={"question": "இன்றைக்கு நான் எவ்வளவு செலவு செய்தேன்.", "mode": "qwen"},
            )
            self.assertEqual(r_colab.status_code, 200, r_colab.text)
            bc = r_colab.json()
            self.assertEqual(bc["llm_engine"], "qwen-api:qwen2.5:3b")
            self.assertEqual(bc["period"]["label"], "Today")
            self.assertIn("₹644.00", bc["reply"])

            get_headers = mock_get.call_args.kwargs["headers"]
            self.assertEqual(get_headers["Authorization"], "Bearer test-bearer-secret")
            self.assertEqual(mock_get.call_args.args[0], "https://demo-colab.ngrok-free.app/health")

            post_url = mock_proxy_post.call_args.args[0]
            post_headers = mock_proxy_post.call_args.kwargs["headers"]
            post_json = mock_proxy_post.call_args.kwargs["json"]
            self.assertEqual(post_url, "https://demo-colab.ngrok-free.app/api/chat")
            self.assertEqual(post_headers["Authorization"], "Bearer test-bearer-secret")
            self.assertIn("prompt", post_json)
            self.assertIn("644.0", post_json["prompt"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
