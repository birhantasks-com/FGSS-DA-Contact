from telegram import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

NUMBER_EMOJIS = ["1⃣", "2⃣", "3⃣", "4⃣", "5⃣"]


def user_main_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton("⏳ Processing"), KeyboardButton("✅ Approved")],
        [KeyboardButton("👨‍🎓 Edit Profile"), KeyboardButton("❌ Rejected")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def edit_profile_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton("🖼️ Picture"), KeyboardButton("👾 Name")],
        [KeyboardButton("🍶 Both"), KeyboardButton("🔙 Back")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def admin_main_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton("💬 New Message"), KeyboardButton("✅ Approved Message")],
        [KeyboardButton("❌ Rejected Message")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def cancel_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [[KeyboardButton("❌ Cancel")]]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def _build_page_inline_keyboard(
    prefix: str,
    scope_key: str,
    page: int,
    total_pages: int,
    item_count: int,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    num_row: list[InlineKeyboardButton] = []
    for idx in range(min(item_count, 5)):
        slot_num = idx + 1
        num_row.append(
            InlineKeyboardButton(
                NUMBER_EMOJIS[idx],
                callback_data=f"{prefix}:pick:{scope_key}:{page}:{slot_num}",
            )
        )
    if num_row:
        rows.append(num_row)

    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                "⬅️ Preview",
                callback_data=f"{prefix}:nav:{scope_key}:{page - 1}",
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                "Next ➡️",
                callback_data=f"{prefix}:nav:{scope_key}:{page + 1}",
            )
        )
    if nav_row:
        rows.append(nav_row)

    return InlineKeyboardMarkup(rows)


def admin_page_inline_keyboard(
    status: str,
    page: int,
    total_pages: int,
    item_count: int,
) -> InlineKeyboardMarkup:
    return _build_page_inline_keyboard(
        prefix="pg",
        scope_key=status,
        page=page,
        total_pages=total_pages,
        item_count=item_count,
    )


def user_page_inline_keyboard(
    bucket: str,
    page: int,
    total_pages: int,
    item_count: int,
) -> InlineKeyboardMarkup:
    return _build_page_inline_keyboard(
        prefix="upg",
        scope_key=bucket,
        page=page,
        total_pages=total_pages,
        item_count=item_count,
    )


def admin_request_inline_keyboard(req_id: int, status: str) -> InlineKeyboardMarkup | None:
    if status in ("new", "processing"):
        return InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Approved", callback_data=f"req:approve:{req_id}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"req:reject:{req_id}"),
            ],
            [
                InlineKeyboardButton("🔙 Back", callback_data="req:back:0"),
            ],
        ])
    return None

def reject_confirm_inline_keyboard(req_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Confirm", callback_data=f"rej:confirm:{req_id}"),
            InlineKeyboardButton("❌ Cancel", callback_data=f"rej:cancel:{req_id}"),
        ]
    ])
