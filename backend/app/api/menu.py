import csv
import io
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log, require_roles
from app.database.session import get_db
from app.models import MenuAlias, MenuCategory, MenuItem, MenuModifier, MenuVariant, User
from app.realtime.ws_manager import ws_manager
from app.schemas.common import MenuItemCreateRequest, MenuItemUpdateRequest

router = APIRouter(prefix="/api/menu", tags=["Menu Management"])
UPLOADS_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"


def _serialize_item(item: MenuItem, cat_name: str) -> dict:
    return {
        "id": item.id,
        "item_code": item.item_code,
        "name": item.name,
        "category_id": item.category_id,
        "category": cat_name,
        "description": item.description,
        "price_paise": item.price_paise,
        "prep_time_minutes": item.prep_time_minutes,
        "is_veg": item.is_veg,
        "available": item.available,
        "is_active": item.is_active,
        "image_url": item.image_url,
        "ingredients": item.ingredients,
        "allergens": item.allergens,
        "multilingual_names": item.multilingual_names,
        "aliases": [a.alias for a in item.aliases],
        "variants": [{"id": v.id, "name": v.name, "price_delta_paise": v.price_delta_paise} for v in item.variants],
        "allowed_customizations": [m.name for m in item.modifiers],
    }


@router.get("")
async def get_menu(
    include_inactive: bool = False,
    category: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    cats = list(
        (
            await db.execute(
                select(MenuCategory)
                .where(MenuCategory.restaurant_id == rest_id)
                .order_by(MenuCategory.sort_order, MenuCategory.name)
            )
        )
        .scalars()
        .all()
    )
    cat_map = {c.id: c.name for c in cats}

    stmt = (
        select(MenuItem)
        .where(MenuItem.restaurant_id == rest_id)
        .options(
            selectinload(MenuItem.aliases),
            selectinload(MenuItem.variants),
            selectinload(MenuItem.modifiers),
        )
        .order_by(MenuItem.item_code)
    )
    if not include_inactive:
        stmt = stmt.where(MenuItem.is_active == True)  # noqa: E712
    items = list((await db.execute(stmt)).scalars().all())
    serialized = [_serialize_item(i, cat_map.get(i.category_id, "General")) for i in items]
    if category:
        serialized = [s for s in serialized if s["category"].lower() == category.lower()]

    return {
        "categories": [{"id": c.id, "name": c.name, "sort_order": c.sort_order} for c in cats],
        "items": serialized,
    }


@router.post("/categories")
async def create_category(
    payload: dict,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Category name is required")
    cat = MenuCategory(restaurant_id=rest_id, name=name, description=payload.get("description", ""))
    db.add(cat)
    await db.commit()
    return {"id": cat.id, "name": cat.name}


@router.post("/items")
async def create_menu_item(
    payload: MenuItemCreateRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    cat = (
        await db.execute(
            select(MenuCategory).where(
                MenuCategory.restaurant_id == rest_id, MenuCategory.name == payload.category_name
            )
        )
    ).scalar_one_or_none()
    if not cat:
        cat = MenuCategory(restaurant_id=rest_id, name=payload.category_name)
        db.add(cat)
        await db.flush()

    existing_code = (
        await db.execute(
            select(MenuItem).where(MenuItem.restaurant_id == rest_id, MenuItem.item_code == payload.item_code)
        )
    ).scalar_one_or_none()
    if existing_code:
        raise HTTPException(status_code=409, detail=f"Item code {payload.item_code} already exists")

    item = MenuItem(
        restaurant_id=rest_id,
        category_id=cat.id,
        item_code=payload.item_code,
        name=payload.name,
        description=payload.description,
        price_paise=payload.price_paise,
        prep_time_minutes=payload.prep_time_minutes,
        is_veg=payload.is_veg,
        available=payload.available,
        image_url=payload.image_url,
        ingredients=payload.ingredients,
        allergens=payload.allergens,
        multilingual_names=payload.multilingual_names,
    )
    db.add(item)
    await db.flush()

    for alias_text in payload.aliases:
        db.add(MenuAlias(menu_item_id=item.id, alias=alias_text.lower()))
    for mod_name in payload.allowed_customizations:
        db.add(MenuModifier(menu_item_id=item.id, name=mod_name))
    for var in payload.variants:
        db.add(MenuVariant(menu_item_id=item.id, name=var["name"], price_delta_paise=var.get("price_delta_paise", 0)))

    await record_audit_log(db, action="MENU_ITEM_CREATED", resource_type="menu_item", resource_id=item.id, actor=current_user)
    await db.commit()
    return {"id": item.id, "item_code": item.item_code, "name": item.name}


@router.patch("/items/{item_id}")
async def update_menu_item(
    item_id: str,
    payload: MenuItemUpdateRequest,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager", "kitchen_staff")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    item = (
        await db.execute(
            select(MenuItem)
            .where(MenuItem.id == item_id, MenuItem.restaurant_id == rest_id)
            .options(selectinload(MenuItem.aliases), selectinload(MenuItem.modifiers), selectinload(MenuItem.variants))
        )
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    if current_user.role == "kitchen_staff":
        # Kitchen can toggle availability only
        if payload.available is not None:
            item.available = payload.available
    else:
        for field in ("name", "description", "price_paise", "prep_time_minutes", "is_veg", "available", "is_active", "image_url"):
            val = getattr(payload, field)
            if val is not None:
                setattr(item, field, val)
        if payload.aliases is not None:
            item.aliases.clear()
            for a in payload.aliases:
                item.aliases.append(MenuAlias(alias=a.lower()))
        if payload.allowed_customizations is not None:
            item.modifiers.clear()
            for m in payload.allowed_customizations:
                item.modifiers.append(MenuModifier(name=m))

    await record_audit_log(db, action="MENU_ITEM_UPDATED", resource_type="menu_item", resource_id=item.id, actor=current_user)
    await db.commit()
    cat = (await db.execute(select(MenuCategory).where(MenuCategory.id == item.category_id))).scalar_one()
    serialized = _serialize_item(item, cat.name)
    await ws_manager.broadcast(
        "kitchen",
        "MENU_UPDATED",
        {"id": item.id, "name": item.name, "available": item.available},
        restaurant_id=rest_id,
    )
    await ws_manager.broadcast(
        "waiter",
        "MENU_UPDATED",
        {"id": item.id, "name": item.name, "available": item.available},
        restaurant_id=rest_id,
    )
    return serialized


@router.delete("/items/{item_id}")
async def deactivate_menu_item(
    item_id: str,
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    item = (
        await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")
    item.is_active = False
    item.available = False
    await db.commit()
    return {"status": "deactivated", "id": item_id}


@router.post("/import-csv")
async def import_menu_csv(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    imported = 0
    for row in reader:
        code = (row.get("item_code") or "").strip()
        name = (row.get("name") or "").strip()
        cat_name = (row.get("category") or "General").strip()
        if not code or not name:
            continue
        cat = (
            await db.execute(select(MenuCategory).where(MenuCategory.restaurant_id == rest_id, MenuCategory.name == cat_name))
        ).scalar_one_or_none()
        if not cat:
            cat = MenuCategory(restaurant_id=rest_id, name=cat_name)
            db.add(cat)
            await db.flush()
        existing = (
            await db.execute(select(MenuItem).where(MenuItem.restaurant_id == rest_id, MenuItem.item_code == code))
        ).scalar_one_or_none()
        if existing:
            continue
        price_paise = int(row.get("price_paise") or (float(row.get("price_inr") or 100) * 100))
        is_veg = str(row.get("is_veg", "true")).lower() in ("true", "1", "yes", "veg")
        item = MenuItem(
            restaurant_id=rest_id,
            category_id=cat.id,
            item_code=code,
            name=name,
            description=row.get("description", ""),
            price_paise=price_paise,
            is_veg=is_veg,
            available=True,
        )
        db.add(item)
        await db.flush()
        aliases = [a.strip().lower() for a in (row.get("aliases") or "").split("|") if a.strip()]
        for a in aliases:
            db.add(MenuAlias(menu_item_id=item.id, alias=a))
        imported += 1

    await db.commit()
    return {"imported_count": imported}


@router.post("/items/{item_id}/image")
async def upload_menu_item_image(
    item_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    item = (
        await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.restaurant_id == rest_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "img.png").suffix or ".png"
    target = UPLOADS_DIR / f"menu_{item.item_code}{ext}"
    target.write_bytes(await file.read())
    item.image_url = f"/uploads/{target.name}"
    await db.commit()
    return {"image_url": item.image_url}
