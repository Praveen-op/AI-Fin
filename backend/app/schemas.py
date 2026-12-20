"""Pydantic request and response schemas for FinTrack AI."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

TransactionType = Literal["expense", "income"]
IngestSource = Literal["manual", "ocr", "voice"]
CurrencyCode = Literal["INR", "USD", "EUR"]
AiMode = Literal["python", "qwen"]
FabMode = Literal["voice", "camera", "off"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=80)
    currency: CurrencyCode = "USD"
    ai_mode: AiMode = "qwen"
    fab_mode: FabMode = "voice"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserSettingsUpdate(BaseModel):
    currency: CurrencyCode | None = None
    name: str | None = Field(default=None, min_length=1, max_length=80)
    ai_mode: AiMode | None = None
    fab_mode: FabMode | None = None


class UserProfile(BaseModel):
    id: str
    email: EmailStr
    name: str
    currency: CurrencyCode = "USD"
    ai_mode: AiMode = "qwen"
    fab_mode: FabMode = "voice"
    created_at: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class ManualIngestRequest(BaseModel):
    type: TransactionType = "expense"
    amount: float = Field(gt=0)
    item: str = ""
    merchant: str = ""
    date: str | None = None
    description: str = ""
    category: str | None = None
    subcategory: str | None = None
    require_confirmation: bool = False


class TextIngestRequest(BaseModel):
    text: str = Field(min_length=1)
    default_type: TransactionType = "expense"
    category: str | None = None
    subcategory: str | None = None
    language: Literal["ta", "en"] = "en"
    voice_engine: str | None = None
    require_confirmation: bool = True


class TransactionUpdateRequest(BaseModel):
    type: TransactionType | None = None
    amount: float | None = Field(default=None, gt=0)
    item: str | None = None
    merchant: str | None = None
    date: str | None = None
    description: str | None = None
    category: str | None = None
    subcategory: str | None = None


class MerchantMappingCreate(BaseModel):
    merchant: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    subcategory: str = Field(default="General", max_length=80)


class CategoryRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    pattern: str = Field(min_length=1, max_length=200)
    is_regex: bool = False
    match_field: Literal["all", "merchant", "item", "description"] = "all"
    category: str = Field(min_length=1, max_length=80)
    subcategory: str = Field(default="General", max_length=80)
    transaction_type: Literal["any", "expense", "income"] = "any"
    priority: int = Field(default=100, ge=1, le=10000)


class CategoryTestRequest(BaseModel):
    text: str = ""
    merchant: str = ""
    item: str = ""
    description: str = ""
    amount: float | None = None
    type: TransactionType = "expense"
    category_override: str | None = None
    subcategory_override: str | None = None


class ConfirmationApproveRequest(BaseModel):
    type: TransactionType | None = None
    amount: float | None = None
    item: str | None = None
    merchant: str | None = None
    date: str | None = None
    description: str | None = None
    category: str | None = None
    subcategory: str | None = None
    save_merchant_mapping: bool = True


class BudgetUpsertRequest(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    monthly_limit: float = Field(gt=0)


class PipelineResult(BaseModel):
    status: Literal["confirmed", "pending_confirmation"]
    transaction: dict[str, Any] | None = None
    confirmation: dict[str, Any] | None = None


class AssistantAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    mode: AiMode | None = None
