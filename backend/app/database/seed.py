import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import hash_password
from app.models import (
    Device,
    Employee,
    MenuAlias,
    MenuCategory,
    MenuItem,
    MenuModifier,
    MenuVariant,
    Outlet,
    Permission,
    PosIntegration,
    Restaurant,
    RestaurantSettings,
    RestaurantTable,
    Role,
    TableSection,
    User,
)


ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
FIXTURES_DIR = ROOT_DIR / "fixtures"

ROLE_DEFINITIONS = [
    ("platform_admin", "Platform Administrator", "Manages multi-tenant restaurants and platform settings."),
    ("restaurant_owner", "Restaurant Owner", "Owns restaurant outlets, onboarding, billing rules and analytics."),
    ("restaurant_manager", "Restaurant Manager", "Manages menu, staff, shifts, wearables, and operations."),
    ("waiter", "Waiter", "Pairs wearables, manages tables, captures orders, serves food."),
    ("kitchen_staff", "Kitchen Staff", "Operates Kitchen Display System and updates preparation status."),
    ("cashier", "Cashier", "Generates bills, processes payments, and reconciles sessions."),
    ("customer_feedback", "Customer Feedback User", "Session-scoped QR feedback submitter."),
]

PERMISSION_MATRIX = {
    "platform_admin": [("*", "*")],
    "restaurant_owner": [
        ("restaurant", "*"), ("outlet", "*"), ("menu", "*"), ("employee", "*"),
        ("device", "*"), ("table", "*"), ("session", "*"), ("order", "*"),
        ("kitchen", "read"), ("billing", "*"), ("payment", "*"), ("feedback", "*"),
        ("analytics", "*"), ("insights", "*"), ("audit", "read"),
    ],
    "restaurant_manager": [
        ("restaurant", "read"), ("outlet", "read"), ("menu", "*"), ("employee", "*"),
        ("device", "*"), ("table", "*"), ("session", "*"), ("order", "*"),
        ("kitchen", "*"), ("billing", "*"), ("payment", "read"), ("feedback", "*"),
        ("analytics", "*"), ("insights", "*"), ("audit", "read"),
    ],
    "waiter": [
        ("menu", "read"), ("device", "pair"), ("table", "read"), ("table", "transfer"),
        ("session", "*"), ("order", "create"), ("order", "read"), ("order", "serve"),
        ("service_request", "*"), ("feedback", "create"), ("billing", "request"),
    ],
    "kitchen_staff": [
        ("menu", "availability"), ("kitchen", "*"), ("order", "kitchen_status"),
    ],
    "cashier": [
        ("table", "read"), ("session", "close"), ("billing", "*"), ("payment", "*"),
    ],
}

DEMO_USERS = [
    ("admin", "admin@neuaura.local", "NEUAURA Platform Admin", "Admin@123", "platform_admin", "en", "EMP-001"),
    ("owner", "owner@neuaura.local", "Ananya Reddy", "Owner@123", "restaurant_owner", "en", "EMP-002"),
    ("manager", "manager@neuaura.local", "Vikram Rao", "Manager@123", "restaurant_manager", "te", "EMP-003"),
    ("waiter", "waiter@neuaura.local", "Demo Waiter", "Waiter@123", "waiter", "te", "EMP-004"),
    ("waiter2", "waiter2@neuaura.local", "Ravi Kumar", "Waiter@123", "waiter", "hi", "EMP-005"),
    ("kitchen", "kitchen@neuaura.local", "Chef Arjun", "Kitchen@123", "kitchen_staff", "hi", "EMP-006"),
    ("cashier", "cashier@neuaura.local", "Priya Nair", "Cashier@123", "cashier", "en", "EMP-007"),
]


async def seed_database(db: AsyncSession) -> dict:
    # 1. Roles & Permissions
    for role_name, display_name, description in ROLE_DEFINITIONS:
        existing_role = (await db.execute(select(Role).where(Role.name == role_name))).scalar_one_or_none()
        if not existing_role:
            db.add(Role(name=role_name, display_name=display_name, description=description))

    for role_name, pairs in PERMISSION_MATRIX.items():
        for resource, action in pairs:
            existing_perm = (
                await db.execute(
                    select(Permission).where(
                        Permission.role_name == role_name,
                        Permission.resource == resource,
                        Permission.action == action,
                    )
                )
            ).scalar_one_or_none()
            if not existing_perm:
                db.add(Permission(role_name=role_name, resource=resource, action=action))

    # 2. Demo Restaurant
    restaurant = (
        await db.execute(select(Restaurant).where(Restaurant.name == "NEUAURA Demo Restaurant"))
    ).scalar_one_or_none()
    if not restaurant:
        restaurant = Restaurant(
            name="NEUAURA Demo Restaurant",
            owner_name="Ananya Reddy",
            city="Hyderabad",
            address="Plot 42, Road No. 36, Jubilee Hills, Hyderabad, Telangana 500033",
            phone="+91-40-4820-9100",
            email="hello@neuaurademo.in",
            currency="INR",
            timezone="Asia/Kolkata",
            supported_languages=["en", "te", "hi", "te-en", "hi-en"],
            onboarding_completed=True,
            onboarding_step=5,
        )
        db.add(restaurant)
        await db.flush()

    # Settings
    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == restaurant.id))
    ).scalar_one_or_none()
    if not rest_settings:
        rest_settings = RestaurantSettings(
            restaurant_id=restaurant.id,
            cgst_rate_bps=0,
            sgst_rate_bps=0,
            service_charge_bps=0,
            default_discount_bps=0,
            demo_zero_tax_mode=True,
            payment_methods=["CASH", "UPI", "CARD"],
            require_recording_consent=True,
            delete_audio_after_processing=True,
            transcript_retention_days=30,
            pos_provider="simulator",
            delay_threshold_minutes=15,
        )
        db.add(rest_settings)

    # 3. Outlets
    main_outlet = (
        await db.execute(
            select(Outlet).where(Outlet.restaurant_id == restaurant.id, Outlet.code == "HYD-JBH")
        )
    ).scalar_one_or_none()
    if not main_outlet:
        main_outlet = Outlet(
            restaurant_id=restaurant.id,
            name="Jubilee Hills Flagship",
            code="HYD-JBH",
            address="Road No. 36, Jubilee Hills, Hyderabad",
            phone="+91-40-4820-9100",
            business_hours={"open": "07:00", "close": "23:30"},
        )
        db.add(main_outlet)
        await db.flush()

    second_outlet = (
        await db.execute(
            select(Outlet).where(Outlet.restaurant_id == restaurant.id, Outlet.code == "HYD-BJH")
        )
    ).scalar_one_or_none()
    if not second_outlet:
        second_outlet = Outlet(
            restaurant_id=restaurant.id,
            name="Banjara Hills Courtyard",
            code="HYD-BJH",
            address="Road No. 12, Banjara Hills, Hyderabad",
            phone="+91-40-4820-9200",
            business_hours={"open": "11:00", "close": "23:30"},
        )
        db.add(second_outlet)
        await db.flush()

    # 4. Demo Users & Employees
    demo_waiter_user = None
    second_waiter_user = None
    for username, email, full_name, raw_pwd, role, lang, emp_code in DEMO_USERS:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if not user:
            user = User(
                restaurant_id=restaurant.id,
                outlet_id=main_outlet.id,
                username=username,
                email=email,
                full_name=full_name,
                password_hash=hash_password(raw_pwd),
                role=role,
                preferred_language=lang,
                phone="+91-98490-12345",
                is_active=True,
                is_demo_user=True,
            )
            db.add(user)
            await db.flush()

        emp = (await db.execute(select(Employee).where(Employee.user_id == user.id))).scalar_one_or_none()
        if not emp:
            db.add(
                Employee(
                    user_id=user.id,
                    restaurant_id=restaurant.id,
                    outlet_id=main_outlet.id,
                    employee_code=emp_code,
                    assigned_section="Main Hall" if role == "waiter" else "Operations",
                    shift_label="Morning & Lunch",
                    is_on_duty=True,
                )
            )
        if username == "waiter":
            demo_waiter_user = user
        elif username == "waiter2":
            second_waiter_user = user

    # 5. Table Sections & 12 Tables (Table 05 in Main Hall assigned to Demo Waiter)
    sections_map = {}
    for idx, sec_name in enumerate(["Main Hall", "Patio", "Family Dining"]):
        sec = (
            await db.execute(
                select(TableSection).where(TableSection.outlet_id == main_outlet.id, TableSection.name == sec_name)
            )
        ).scalar_one_or_none()
        if not sec:
            sec = TableSection(
                restaurant_id=restaurant.id,
                outlet_id=main_outlet.id,
                name=sec_name,
                sort_order=idx,
            )
            db.add(sec)
            await db.flush()
        sections_map[sec_name] = sec

    for num in range(1, 13):
        t_num = f"{num:02d}"
        sec_name = "Main Hall" if num <= 6 else ("Patio" if num <= 9 else "Family Dining")
        cap = 4 if num <= 8 else 6
        assigned_id = demo_waiter_user.id if num <= 6 else (second_waiter_user.id if second_waiter_user else None)
        existing_table = (
            await db.execute(
                select(RestaurantTable).where(
                    RestaurantTable.outlet_id == main_outlet.id,
                    RestaurantTable.table_number == t_num,
                )
            )
        ).scalar_one_or_none()
        if not existing_table:
            db.add(
                RestaurantTable(
                    restaurant_id=restaurant.id,
                    outlet_id=main_outlet.id,
                    section_id=sections_map[sec_name].id,
                    section_name=sec_name,
                    table_number=t_num,
                    capacity=cap,
                    assigned_waiter_id=assigned_id,
                    status="AVAILABLE",
                )
            )

    # 6. Wearable Devices (NEU-001 & NEU-002)
    devices_spec = [
        ("NEU-001", "NEUAURA One Badge #1", "SIMULATOR", "1.0.0-sim", "1001", 94),
        ("NEU-002", "NEUAURA One Badge #2", "SIMULATOR", "1.0.0-sim", "1002", 88),
        ("NEU-ESP-01", "NEUAURA One ESP32-S3 DevKit", "ESP32_S3", "1.0.0-fw", "2001", 100),
    ]
    for code, name, hw, fw, pairing_code, battery in devices_spec:
        dev = (await db.execute(select(Device).where(Device.device_code == code))).scalar_one_or_none()
        if not dev:
            db.add(
                Device(
                    restaurant_id=restaurant.id,
                    outlet_id=main_outlet.id,
                    device_code=code,
                    name=name,
                    hardware_type=hw,
                    firmware_version=fw,
                    pairing_code=pairing_code,
                    device_secret_hash=hash_password(f"secret-{code}"),
                    connection_status="DISCONNECTED",
                    led_state="OFF",
                    battery_percent=battery,
                )
            )

    # 7. POS Integration
    pos = (
        await db.execute(select(PosIntegration).where(PosIntegration.restaurant_id == restaurant.id))
    ).scalar_one_or_none()
    if not pos:
        db.add(
            PosIntegration(
                restaurant_id=restaurant.id,
                provider="simulator",
                is_enabled=True,
                connection_status="SIMULATED_CONNECTED",
                config={"sync_menu": True, "sync_kot": True, "auto_reconcile": True},
            )
        )

    # 8. Menu Categories & Items from fixtures/seed_menu_items.json
    menu_fixture_path = FIXTURES_DIR / "seed_menu_items.json"
    menu_items_created = 0
    if menu_fixture_path.exists():
        items_data = json.loads(menu_fixture_path.read_text(encoding="utf-8"))
        category_cache: dict[str, MenuCategory] = {}
        for idx, item_data in enumerate(items_data):
            cat_name = item_data["category"]
            if cat_name not in category_cache:
                cat = (
                    await db.execute(
                        select(MenuCategory).where(
                            MenuCategory.restaurant_id == restaurant.id, MenuCategory.name == cat_name
                        )
                    )
                ).scalar_one_or_none()
                if not cat:
                    cat = MenuCategory(
                        restaurant_id=restaurant.id,
                        name=cat_name,
                        sort_order=len(category_cache),
                    )
                    db.add(cat)
                    await db.flush()
                category_cache[cat_name] = cat
            cat = category_cache[cat_name]

            existing_item = (
                await db.execute(
                    select(MenuItem).where(
                        MenuItem.restaurant_id == restaurant.id,
                        MenuItem.item_code == item_data["item_id"],
                    )
                )
            ).scalar_one_or_none()
            if not existing_item:
                menu_item = MenuItem(
                    restaurant_id=restaurant.id,
                    category_id=cat.id,
                    item_code=item_data["item_id"],
                    name=item_data["name"],
                    description=item_data.get("description", ""),
                    price_paise=item_data["price_paise"],
                    prep_time_minutes=item_data.get("prep_time_minutes", 12),
                    is_veg=item_data.get("is_veg", True),
                    available=item_data.get("available", True),
                    ingredients=item_data.get("ingredients", []),
                    allergens=item_data.get("allergens", []),
                    multilingual_names=item_data.get("multilingual_names", {}),
                    external_pos_item_id=f"POS-{item_data['item_id']}",
                )
                db.add(menu_item)
                await db.flush()

                for alias_text in item_data.get("aliases", []):
                    db.add(MenuAlias(menu_item_id=menu_item.id, alias=alias_text.lower()))
                for variant in item_data.get("variants", []):
                    db.add(
                        MenuVariant(
                            menu_item_id=menu_item.id,
                            name=variant["name"],
                            price_delta_paise=variant.get("price_delta_paise", 0),
                        )
                    )
                for mod in item_data.get("allowed_customizations", []):
                    db.add(MenuModifier(menu_item_id=menu_item.id, name=mod, price_paise=0, is_addon=False))
                menu_items_created += 1

    await db.commit()
    return {
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "main_outlet_id": main_outlet.id,
        "menu_items_created": menu_items_created,
    }
