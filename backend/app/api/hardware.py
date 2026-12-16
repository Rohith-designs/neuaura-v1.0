
import os
import secrets
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import enforce_restaurant_scope, get_current_user
from app.config import get_settings
from app.database.session import get_db
from app.models import Restaurant, User

router = APIRouter(
    prefix="/api/hardware",
    tags=["Hardware Integration"]
)

latest_transcript = None


class HardwareTranscript(BaseModel):
    device_id: str = Field(default="NEUAURA-001", max_length=100)
    transcript: str = Field(min_length=1, max_length=8000)
    language: str = Field(default="en-IN", max_length=20)


def verify_demo_token(token):
    if not get_settings().is_demo_mode:
        raise HTTPException(status_code=404)

    expected = os.getenv("NEUAURA_HARDWARE_DEMO_TOKEN")

    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Hardware demo token not configured"
        )

    if not token or not secrets.compare_digest(
        token.encode(), expected.encode()
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid hardware token"
        )


@router.post("/transcript")
async def receive_transcript(
    payload: HardwareTranscript,
    x_hardware_token: str = Header(default="")
):
    global latest_transcript

    verify_demo_token(x_hardware_token)

    if not payload.transcript.strip():
        raise HTTPException(
            status_code=400,
            detail="Transcript cannot be empty"
        )

    latest_transcript = {
        "id": str(uuid4()),
        "device_id": payload.device_id,
        "transcript": payload.transcript.strip(),
        "language": payload.language,
        "source": "wearable",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    print(
        "[NEUAURA HARDWARE] Transcript received from",
        payload.device_id
    )

    return {
        "success": True,
        "data": latest_transcript
    }


@router.get("/transcript")
async def get_transcript(
    x_hardware_token: str = Header(default="")
):
    verify_demo_token(x_hardware_token)

    return {
        "success": True,
        "data": latest_transcript
    }


@router.get("/waiter/transcript")
async def get_waiter_transcript(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve the latest hardware wearable transcript for the designated demo waiter."""
    if not get_settings().is_demo_mode:
        raise HTTPException(
            status_code=404,
            detail="Hardware wearable demo endpoint is only available in demo mode",
        )

    rest_id = enforce_restaurant_scope(current_user, None)
    restaurant = (
        await db.execute(select(Restaurant).where(Restaurant.id == rest_id))
    ).scalar_one_or_none()

    designated_waiter_username = os.getenv("NEUAURA_HARDWARE_DEMO_WAITER_USERNAME", "waiter")
    designated_restaurant_name = os.getenv(
        "NEUAURA_HARDWARE_DEMO_RESTAURANT_NAME", "NEUAURA Demo Restaurant"
    )

    if (
        not current_user.is_demo_user
        or current_user.role != "waiter"
        or current_user.username != designated_waiter_username
        or restaurant is None
        or restaurant.name != designated_restaurant_name
    ):
        raise HTTPException(
            status_code=403,
            detail="NEUAURA wearable transcript feed is restricted to the designated demo waiter and restaurant.",
        )

    return {
        "success": True,
        "data": latest_transcript,
    }
