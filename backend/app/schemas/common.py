from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class DemoLoginRequest(BaseModel):
    role: Optional[str] = None
    username: Optional[str] = None


class UserOut(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    role: str
    restaurant_id: Optional[str] = None
    outlet_id: Optional[str] = None
    preferred_language: str
    phone: str
    is_active: bool
    is_demo_user: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    mode: str
    user: UserOut


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    preferred_language: Optional[str] = None
    phone: Optional[str] = None


class OnboardingRequest(BaseModel):
    restaurant_name: str
    owner_name: str
    city: str = "Hyderabad"
    address: str = ""
    phone: str = ""
    email: str = ""
    logo_url: Optional[str] = None
    supported_languages: list[str] = Field(default_factory=lambda: ["en", "te", "hi", "te-en", "hi-en"])
    outlet_name: str = "Main Outlet"
    outlet_code: str = "MAIN-01"
    business_hours: dict[str, str] = Field(default_factory=lambda: {"open": "08:00", "close": "23:00"})
    sections: list[str] = Field(default_factory=lambda: ["Main Hall", "Patio", "Family Dining"])
    table_count: int = Field(default=10, ge=1, le=100)
    cgst_rate_bps: int = Field(default=0, ge=0, le=2500)
    sgst_rate_bps: int = Field(default=0, ge=0, le=2500)
    service_charge_bps: int = Field(default=0, ge=0, le=2500)
    demo_zero_tax_mode: bool = True
    payment_methods: list[str] = Field(default_factory=lambda: ["CASH", "UPI", "CARD"])
    onboarding_step: int = 5
    onboarding_completed: bool = True


class OutletCreateRequest(BaseModel):
    name: str
    code: str
    address: str = ""
    phone: str = ""
    business_hours: dict[str, str] = Field(default_factory=lambda: {"open": "08:00", "close": "23:00"})


class EmployeeCreateRequest(BaseModel):
    username: str
    email: str
    full_name: str
    password: str
    role: str
    preferred_language: str = "en"
    phone: str = ""
    employee_code: str
    assigned_section: Optional[str] = None
    shift_label: str = "General"
    outlet_id: Optional[str] = None


class EmployeeUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    assigned_section: Optional[str] = None
    shift_label: Optional[str] = None
    is_on_duty: Optional[bool] = None
    is_active: Optional[bool] = None
    preferred_language: Optional[str] = None


class DeviceRegisterRequest(BaseModel):
    device_code: str
    name: str
    hardware_type: str = "SIMULATOR"
    firmware_version: str = "1.0.0-sim"
    pairing_code: Optional[str] = None
    outlet_id: Optional[str] = None


class DevicePairRequest(BaseModel):
    device_code: str
    pairing_code: Optional[str] = None
    waiter_user_id: Optional[str] = None


class DeviceStatusEventRequest(BaseModel):
    device_code: str
    event_type: str
    connection_status: Optional[str] = None
    led_state: Optional[str] = None
    battery_percent: Optional[int] = None
    is_charging: Optional[bool] = None
    vibration_pattern: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)


class SessionStartRequest(BaseModel):
    table_id: str
    customer_count: int = Field(default=2, ge=1, le=20)
    device_id: Optional[str] = None


class ConsentRequest(BaseModel):
    granted: bool
    method: str = "waiter_prompt"
    notes: str = ""


class TableTransferRequest(BaseModel):
    target_waiter_id: str


class MenuItemCreateRequest(BaseModel):
    category_name: str
    item_code: str
    name: str
    description: str = ""
    price_paise: int = Field(ge=0)
    prep_time_minutes: int = Field(default=12, ge=1, le=120)
    is_veg: bool = True
    available: bool = True
    image_url: Optional[str] = None
    ingredients: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    multilingual_names: dict[str, str] = Field(default_factory=dict)
    aliases: list[str] = Field(default_factory=list)
    allowed_customizations: list[str] = Field(default_factory=list)
    variants: list[dict[str, Any]] = Field(default_factory=list)


class MenuItemUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price_paise: Optional[int] = Field(default=None, ge=0)
    prep_time_minutes: Optional[int] = None
    is_veg: Optional[bool] = None
    available: Optional[bool] = None
    is_active: Optional[bool] = None
    image_url: Optional[str] = None
    aliases: Optional[list[str]] = None
    allowed_customizations: Optional[list[str]] = None


class TranscribeRequest(BaseModel):
    transcript: Optional[str] = None
    language: str = "auto"
    session_id: Optional[str] = None
    source: str = "manual"
    is_simulated_sample: bool = False


class TranslateRequest(BaseModel):
    text: str
    source_language: str = "auto"
    target_language: str = "en"
    speaker: Literal["customer", "waiter"] = "customer"
    session_id: Optional[str] = None


class SpeakRequest(BaseModel):
    text: str
    language: str = "en"
    speaker_voice: Optional[str] = None


class OrderExtractRequest(BaseModel):
    session_id: str
    transcript: str
    language: str = "auto"
    speaker: str = "customer"
    conversation_id: Optional[str] = None
    source: str = "manual"
    existing_draft_id: Optional[str] = None
    capture_id: Optional[str] = Field(default=None, max_length=80)
    edited_items: Optional[list["OrderDraftItemInput"]] = None


class OrderDraftItemInput(BaseModel):
    menu_item_id: str
    quantity: int = Field(ge=1, le=50)
    variant_name: Optional[str] = None
    customizations: list[str] = Field(default_factory=list)
    notes: str = ""


class OrderConfirmRequest(BaseModel):
    session_id: str
    draft_id: Optional[str] = None
    idempotency_key: str
    items: list[OrderDraftItemInput]
    special_instructions: str = ""
    priority: str = "NORMAL"
    was_corrected: bool = False
    original_transcript: Optional[str] = None


class OrderStatusUpdateRequest(BaseModel):
    status: str
    reason: str = ""
    kitchen_notes: Optional[str] = None


class OrderItemStatusUpdateRequest(BaseModel):
    prep_status: str


class ServiceRequestCreate(BaseModel):
    session_id: str
    request_type: str = "OTHER"
    description: str
    priority: str = "NORMAL"


class ServiceRequestUpdate(BaseModel):
    status: str


class BillGenerateRequest(BaseModel):
    session_id: str
    split_count: int = Field(default=1, ge=1, le=20)
    discount_paise: int = Field(default=0, ge=0)
    adjustment_paise: int = 0
    adjustment_reason: str = ""


class SessionCloseRequest(BaseModel):
    allow_empty: bool = False
    reason: str = ""


class PaymentCreateRequest(BaseModel):
    bill_id: str
    method: str  # CASH, UPI, CARD
    amount_paise: int = Field(gt=0)
    idempotency_key: str
    bill_version: Optional[int] = None
    simulate_outcome: str = "SUCCEEDED"  # SUCCEEDED, PENDING, FAILED, TIMEOUT


class PaymentVerifyRequest(BaseModel):
    payment_id: str
    outcome: str = "SUCCEEDED"  # SUCCEEDED, FAILED, REVERSED
    external_txn_id: Optional[str] = None


class FeedbackSubmitRequest(BaseModel):
    session_id: Optional[str] = None
    feedback_token: Optional[str] = None
    order_id: Optional[str] = None
    capture_method: str = "MANUAL"  # VOICE, QR, MANUAL
    language: str = "auto"
    original_text: str = ""
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    category: str = "overall_experience"
    skipped: bool = False


class SentimentOverrideRequest(BaseModel):
    overall_sentiment: str
    notes: str = ""
