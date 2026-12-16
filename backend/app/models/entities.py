import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base, UTCDateTime, utcnow


def new_id() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# 1. Restaurant, Outlets & Settings
# ---------------------------------------------------------------------------

class Restaurant(Base, TimestampMixin):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), default="Hyderabad", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    supported_languages: Mapped[list] = mapped_column(
        JSON, default=lambda: ["en", "te", "hi", "te-en", "hi-en"], nullable=False
    )
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onboarding_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    outlets: Mapped[list["Outlet"]] = relationship(back_populates="restaurant", cascade="all, delete-orphan")
    settings: Mapped[Optional["RestaurantSettings"]] = relationship(
        back_populates="restaurant", uselist=False, cascade="all, delete-orphan"
    )


class Outlet(Base, TimestampMixin):
    __tablename__ = "outlets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    business_hours: Mapped[dict] = mapped_column(
        JSON, default=lambda: {"open": "07:00", "close": "23:00"}, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="outlets")

    __table_args__ = (UniqueConstraint("restaurant_id", "code", name="uq_outlet_restaurant_code"),)


class RestaurantSettings(Base, TimestampMixin):
    __tablename__ = "restaurant_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), unique=True, index=True
    )
    cgst_rate_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # basis points (250 = 2.5%)
    sgst_rate_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    service_charge_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    default_discount_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    demo_zero_tax_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    payment_methods: Mapped[list] = mapped_column(
        JSON, default=lambda: ["CASH", "UPI", "CARD"], nullable=False
    )
    require_recording_consent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    delete_audio_after_processing: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    transcript_retention_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    pos_provider: Mapped[str] = mapped_column(String(40), default="simulator", nullable=False)
    delay_threshold_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    shared_food_runner_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="settings")


# ---------------------------------------------------------------------------
# 2. RBAC, Users, Employees & Shifts
# ---------------------------------------------------------------------------

class Role(Base, TimestampMixin):
    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    role_name: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    resource: Mapped[str] = mapped_column(String(60), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (UniqueConstraint("role_name", "resource", "action", name="uq_role_resource_action"),)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("restaurants.id", ondelete="SET NULL"), nullable=True, index=True
    )
    outlet_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    employee: Mapped[Optional["Employee"]] = relationship(back_populates="user", uselist=False)


class Employee(Base, TimestampMixin):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    employee_code: Mapped[str] = mapped_column(String(30), nullable=False)
    assigned_section: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    shift_label: Mapped[str] = mapped_column(String(40), default="General", nullable=False)
    is_on_duty: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(back_populates="employee")

    __table_args__ = (UniqueConstraint("restaurant_id", "employee_code", name="uq_emp_rest_code"),)


class Shift(Base, TimestampMixin):
    __tablename__ = "shifts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", nullable=False)  # ACTIVE, ENDED
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


# ---------------------------------------------------------------------------
# 3. Wearable Devices
# ---------------------------------------------------------------------------

class Device(Base, TimestampMixin):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    device_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)  # e.g. NEU-001
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    hardware_type: Mapped[str] = mapped_column(String(40), default="SIMULATOR", nullable=False)  # SIMULATOR / ESP32_S3
    firmware_version: Mapped[str] = mapped_column(String(30), default="1.0.0-sim", nullable=False)
    pairing_code: Mapped[str] = mapped_column(String(16), nullable=False)
    device_secret_hash: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    connection_status: Mapped[str] = mapped_column(
        String(30), default="DISCONNECTED", nullable=False
    )  # CONNECTED, DISCONNECTED, RECORDING, TRANSMITTING, PROCESSING, ERROR, MAINTENANCE, DISABLED
    led_state: Mapped[str] = mapped_column(String(20), default="OFF", nullable=False)
    battery_percent: Mapped[int] = mapped_column(Integer, default=92, nullable=False)
    is_charging: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_maintenance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    last_vibration: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    last_notification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DeviceAssignment(Base, TimestampMixin):
    __tablename__ = "device_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    waiter_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    paired_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    unpaired_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class DeviceEvent(Base, TimestampMixin):
    __tablename__ = "device_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    led_state: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    vibration_pattern: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    battery_percent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# 4. Tables & Service Sessions
# ---------------------------------------------------------------------------

class TableSection(Base, TimestampMixin):
    __tablename__ = "table_sections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class RestaurantTable(Base, TimestampMixin):
    __tablename__ = "restaurant_tables"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    section_id: Mapped[Optional[str]] = mapped_column(ForeignKey("table_sections.id", ondelete="SET NULL"))
    section_name: Mapped[str] = mapped_column(String(80), default="Main Hall", nullable=False)
    table_number: Mapped[str] = mapped_column(String(20), nullable=False)  # e.g. "05"
    capacity: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    assigned_waiter_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(30), default="AVAILABLE", nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (UniqueConstraint("outlet_id", "table_number", name="uq_outlet_table_number"),)


class ServiceSession(Base, TimestampMixin):
    __tablename__ = "service_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("restaurant_tables.id", ondelete="CASCADE"), index=True)
    waiter_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    device_id: Mapped[Optional[str]] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    customer_count: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", nullable=False, index=True)  # ACTIVE, CLOSED
    consent_status: Mapped[str] = mapped_column(
        String(20), default="PENDING", nullable=False
    )  # PENDING, GRANTED, REFUSED
    feedback_token: Mapped[str] = mapped_column(String(64), unique=True, default=new_id, nullable=False)
    feedback_token_expires_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    consent_updated_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    closed_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    closure_reason: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (
        Index(
            "uq_active_session_per_table",
            "table_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )


# ---------------------------------------------------------------------------
# 5. Menu Management
# ---------------------------------------------------------------------------

class MenuCategory(Base, TimestampMixin):
    __tablename__ = "menu_categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_category_restaurant_name"),)


class MenuItem(Base, TimestampMixin):
    __tablename__ = "menu_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("menu_categories.id", ondelete="CASCADE"), index=True)
    item_code: Mapped[str] = mapped_column(String(30), nullable=False)  # e.g., CB001, FL001
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_time_minutes: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    is_veg: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    ingredients: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    allergens: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    multilingual_names: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    external_pos_item_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    aliases: Mapped[list["MenuAlias"]] = relationship(back_populates="menu_item", cascade="all, delete-orphan")
    variants: Mapped[list["MenuVariant"]] = relationship(back_populates="menu_item", cascade="all, delete-orphan")
    modifiers: Mapped[list["MenuModifier"]] = relationship(back_populates="menu_item", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("restaurant_id", "item_code", name="uq_menuitem_rest_code"),)


class MenuAlias(Base, TimestampMixin):
    __tablename__ = "menu_aliases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(16), default="multi", nullable=False)

    menu_item: Mapped["MenuItem"] = relationship(back_populates="aliases")


class MenuVariant(Base, TimestampMixin):
    __tablename__ = "menu_variants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    price_delta_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    menu_item: Mapped["MenuItem"] = relationship(back_populates="variants")


class MenuModifier(Base, TimestampMixin):
    __tablename__ = "menu_modifiers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_addon: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    menu_item: Mapped["MenuItem"] = relationship(back_populates="modifiers")


class ItemAvailability(Base, TimestampMixin):
    __tablename__ = "item_availability"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(160), default="", nullable=False)

    __table_args__ = (UniqueConstraint("menu_item_id", "outlet_id", name="uq_item_outlet_avail"),)


# ---------------------------------------------------------------------------
# 6. Consent, Conversations, Audio & Translation
# ---------------------------------------------------------------------------

class ConsentRecord(Base, TimestampMixin):
    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    method: Mapped[str] = mapped_column(String(40), default="waiter_prompt", nullable=False)
    recorded_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(30), default="ORDER", nullable=False)  # ORDER, TRANSLATION, FEEDBACK, SERVICE
    detected_language: Mapped[str] = mapped_column(String(20), default="en", nullable=False)
    source: Mapped[str] = mapped_column(String(30), default="manual", nullable=False)  # microphone, wearable, manual, sample


class ConversationMessage(Base, TimestampMixin):
    __tablename__ = "conversation_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    speaker: Mapped[str] = mapped_column(String(20), default="customer", nullable=False)  # customer, waiter, system
    language: Mapped[str] = mapped_column(String(20), default="en", nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_language: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    intent: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    provider: Mapped[str] = mapped_column(String(40), default="demo", nullable=False)


class AudioProcessingEvent(Base, TimestampMixin):
    __tablename__ = "audio_processing_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[Optional[str]] = mapped_column(ForeignKey("service_sessions.id", ondelete="SET NULL"))
    device_id: Mapped[Optional[str]] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    input_source: Mapped[str] = mapped_column(String(40), default="browser_mic", nullable=False)
    noise_suppression_method: Mapped[str] = mapped_column(String(50), default="spectral_gate_vad", nullable=False)
    sample_rate_hz: Mapped[int] = mapped_column(Integer, default=16000, nullable=False)
    channels: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processing_latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rms_db_before: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rms_db_after: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speech_segments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clipping_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw_transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    processed_transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(40), default="demo", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="PROCESSED", nullable=False)


class Translation(Base, TimestampMixin):
    __tablename__ = "translations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[Optional[str]] = mapped_column(ForeignKey("service_sessions.id", ondelete="SET NULL"))
    speaker: Mapped[str] = mapped_column(String(20), default="customer", nullable=False)
    source_language: Mapped[str] = mapped_column(String(20), nullable=False)
    target_language: Mapped[str] = mapped_column(String(20), nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="demo", nullable=False)


# ---------------------------------------------------------------------------
# 7. Order Drafts, Orders & Kitchen Tickets
# ---------------------------------------------------------------------------

class OrderDraft(Base, TimestampMixin):
    __tablename__ = "order_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    waiter_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    original_transcript: Mapped[str] = mapped_column(Text, default="", nullable=False)
    translated_transcript: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detected_intent: Mapped[str] = mapped_column(String(40), default="PLACE_ORDER", nullable=False)
    items_payload: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    uncertain_fields: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    clarification_questions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    unavailable_items: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    requires_clarification: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estimated_total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="DRAFT", nullable=False
    )  # DRAFT, CONFIRMED, CANCELLED


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("restaurant_tables.id", ondelete="CASCADE"), index=True)
    waiter_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    draft_id: Mapped[Optional[str]] = mapped_column(ForeignKey("order_drafts.id", ondelete="SET NULL"))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    payload_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    round_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="NEW", nullable=False, index=True
    )  # NEW, ACCEPTED, PREPARING, READY, SERVED, REJECTED, CANCELLED
    priority: Mapped[str] = mapped_column(String(20), default="NORMAL", nullable=False)  # NORMAL, HIGH, RUSH
    is_delayed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    special_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    kitchen_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    subtotal_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    original_transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    was_corrected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    preparing_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    ready_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    served_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("session_id", "round_number", name="uq_order_session_round"),)


class OrderItem(Base, TimestampMixin):
    __tablename__ = "order_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id", ondelete="RESTRICT"), index=True)
    item_code: Mapped[str] = mapped_column(String(30), nullable=False)
    item_name: Mapped[str] = mapped_column(String(140), nullable=False)
    variant_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    addon_price_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    customizations: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    prep_status: Mapped[str] = mapped_column(
        String(30), default="NEW", nullable=False
    )  # NEW, PREPARING, READY, SERVED, CANCELLED, UNAVAILABLE

    order: Mapped["Order"] = relationship(back_populates="items")
    modifiers: Mapped[list["OrderItemModifier"]] = relationship(
        back_populates="order_item", cascade="all, delete-orphan"
    )


class OrderItemModifier(Base, TimestampMixin):
    __tablename__ = "order_item_modifiers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_item_id: Mapped[str] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"), index=True)
    modifier_name: Mapped[str] = mapped_column(String(100), nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    order_item: Mapped["OrderItem"] = relationship(back_populates="modifiers")


class OrderStatusHistory(Base, TimestampMixin):
    __tablename__ = "order_status_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    changed_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)


class KitchenTicket(Base, TimestampMixin):
    __tablename__ = "kitchen_tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ticket_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="NEW", nullable=False)
    printed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


# ---------------------------------------------------------------------------
# 8. Service Requests
# ---------------------------------------------------------------------------

class ServiceRequest(Base, TimestampMixin):
    __tablename__ = "service_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("restaurant_tables.id", ondelete="CASCADE"), index=True)
    assigned_employee_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_type: Mapped[str] = mapped_column(String(60), nullable=False)  # WATER, SPOONS, CLEAN_TABLE, BILL, MANAGER, OTHER
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="NORMAL", nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="PENDING", nullable=False, index=True
    )  # PENDING, ACKNOWLEDGED, IN_PROGRESS, COMPLETED
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


# ---------------------------------------------------------------------------
# 9. Billing & Payments
# ---------------------------------------------------------------------------

class Bill(Base, TimestampMixin):
    __tablename__ = "bills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    bill_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("restaurant_tables.id", ondelete="CASCADE"), index=True)
    subtotal_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cgst_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sgst_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    service_charge_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    adjustment_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    paid_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    remaining_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="GENERATED", nullable=False, index=True
    )  # DRAFT, GENERATED, PAYMENT_PENDING, PARTIALLY_PAID, PAID, CANCELLED, REFUNDED
    split_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    stale_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    orders_fingerprint: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    adjustment_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    generated_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    paid_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    items: Mapped[list["BillItem"]] = relationship(back_populates="bill", cascade="all, delete-orphan")


class BillItem(Base, TimestampMixin):
    __tablename__ = "bill_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    order_item_id: Mapped[str] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"), index=True)
    item_name: Mapped[str] = mapped_column(String(140), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    customizations: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    bill: Mapped["Bill"] = relationship(back_populates="items")


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    payment_reference: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # CASH, UPI, CARD
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="PENDING", nullable=False, index=True
    )  # PENDING, SUCCEEDED, FAILED, REVERSED, TIMED_OUT
    provider: Mapped[str] = mapped_column(String(40), default="simulator", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    external_txn_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bill_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    payload_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cashier_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    verified_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class PaymentEvent(Base, TimestampMixin):
    __tablename__ = "payment_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    payment_id: Mapped[str] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# 10. Customer Feedback & Sentiment Analysis
# ---------------------------------------------------------------------------

class Feedback(Base, TimestampMixin):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[str] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("service_sessions.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[Optional[str]] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    capture_method: Mapped[str] = mapped_column(String(20), default="QR", nullable=False)  # VOICE, QR, MANUAL
    language: Mapped[str] = mapped_column(String(20), default="en", nullable=False)
    original_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rating: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    category: Mapped[str] = mapped_column(String(40), default="overall_experience", nullable=False)
    skipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    menu_item_refs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    aspects: Mapped[list["FeedbackAspect"]] = relationship(back_populates="feedback", cascade="all, delete-orphan")
    sentiment_result: Mapped[Optional["SentimentResult"]] = relationship(
        back_populates="feedback", uselist=False, cascade="all, delete-orphan"
    )


    scoring: Mapped[Optional["FeedbackScoring"]] = relationship(uselist=False, cascade="all, delete-orphan")


class FeedbackScoring(Base):
    """Separate additive table so existing customer star ratings stay intact."""
    __tablename__ = "feedback_scoring"
    feedback_id: Mapped[str] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, nullable=False)


class ExtractionReceipt(Base):
    __tablename__ = "order_capture_receipts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("order_drafts.id", ondelete="CASCADE"), index=True)


class FeedbackAspect(Base, TimestampMixin):
    __tablename__ = "feedback_aspects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    feedback_id: Mapped[str] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    sentiment: Mapped[str] = mapped_column(String(20), nullable=False)  # positive, negative, neutral, mixed, uncertain
    related_item: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    supporting_text: Mapped[str] = mapped_column(Text, default="", nullable=False)

    feedback: Mapped["Feedback"] = relationship(back_populates="aspects")


class SentimentResult(Base, TimestampMixin):
    __tablename__ = "sentiment_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    feedback_id: Mapped[str] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"), unique=True, index=True)
    overall_sentiment: Mapped[str] = mapped_column(String(20), nullable=False)
    requires_manager_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    manager_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    manager_override_sentiment: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    measured_kitchen_delay_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="deterministic", nullable=False)

    feedback: Mapped["Feedback"] = relationship(back_populates="sentiment_result")


# ---------------------------------------------------------------------------
# 11. Notifications, POS Integrations, AI Insights & Audit Logs
# ---------------------------------------------------------------------------

class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    target_role: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="INFO", nullable=False)
    related_entity_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    related_entity_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class PosIntegration(Base, TimestampMixin):
    __tablename__ = "pos_integrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40), default="simulator", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    connection_status: Mapped[str] = mapped_column(String(30), default="SIMULATED_CONNECTED", nullable=False)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class IntegrationLog(Base, TimestampMixin):
    __tablename__ = "integration_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    integration_type: Mapped[str] = mapped_column(String(40), nullable=False)  # POS, PAYMENT, SPEECH, LLM
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    request_summary: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    response_summary: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class AiInsight(Base, TimestampMixin):
    __tablename__ = "ai_insights"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[Optional[str]] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"))
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="INFO", nullable=False)
    supporting_metrics: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    time_range: Mapped[str] = mapped_column(String(60), default="last_30_days", nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="deterministic", nullable=False)


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    restaurant_id: Mapped[Optional[str]] = mapped_column(ForeignKey("restaurants.id", ondelete="SET NULL"), index=True)
    actor_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    actor_role: Mapped[str] = mapped_column(String(50), default="system", nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
