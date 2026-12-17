import html
import logging
import math
from telegram import Update
from telegram.ext import ContextTypes
from config import ADMIN_IDS
from database import (
    upsert_user,
    create_profile_request,
    count_requests_by_status,
    get_requests_page,
    count_user_requests_by_statuses,
    get_user_requests_page,
    get_request_by_id,
    mark_request_processing,
    approve_request,
)
from keyboards import (
    user_main_keyboard,
    edit_profile_keyboard,
    admin_main_keyboard,
    cancel_keyboard,
    admin_page_inline_keyboard,
    user_page_inline_keyboard,
    admin_request_inline_keyboard,
)

logger = logging.getLogger(__name__)

PAGE_SIZE = 5

STATUS_TITLES = {
    "new": "💬 New Messages",
    "processing": "⏳ Processing Messages",
    "approved": "✅ Approved Messages",
}

USER_BUCKETS = {
    "proc": ("⏳ Processing", ["new", "processing"]),
    "app": ("✅ Approved", ["approved"]),
}


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in ADMIN_IDS


def _esc(val: str | None) -> str:
    return html.escape(val or "")


def _short_detail(row) -> str:
    if row["edit_type"] == "picture":
        return "🖼️ Profile Picture"
    return f"👾 Name: {_esc(row['requested_name'])}"


def _format_request_card(row, include_user: bool = False) -> str:
    if row["edit_type"] == "picture":
        detail_line = "Requested Change: <b>🖼️ Profile Picture</b>"
    else:
        detail_line = f"Requested Name: <b>👾 {_esc(row['requested_name'])}</b>"

    note_line = f"\nAdmin Note: {_esc(row['admin_note'])}" if row["admin_note"] else ""
    user_line = ""
    if include_user:
        uname = f"@{_esc(row['username'])}" if row["username"] else "no username"
        user_line = (
            f"User: {_esc(row['current_tg_name'])} ({uname}) | "
            f"ID: <code>{row['user_id']}</code>\n"
        )

    return (
        f"Request #{row['id']} | Status: <b>{_esc(row['status'].upper())}</b>\n"
        f"{user_line}"
        f"{detail_line}\n"
        f"Updated: {_esc(row['updated_at'])}"
        f"{note_line}"
    )


def _build_admin_page_payload(status: str, page: int = 1):
    title = STATUS_TITLES.get(status, status.title())
    total_count = count_requests_by_status(status)
    if total_count == 0:
        return f"No {_esc(title.lower())} found.", None

    total_pages = max(1, math.ceil(total_count / PAGE_SIZE))
    page = max(1, min(page, total_pages))
    rows = get_requests_page(status=status, page=page, page_size=PAGE_SIZE)

    start_num = (page - 1) * PAGE_SIZE + 1
    lines = [
        f"<b>{_esc(title)}</b> (Page <b>{page}/{total_pages}</b> | Total: <b>{total_count}</b>)\n"
    ]
    for offset, row in enumerate(rows):
        display_num = start_num + offset
        uname = f"@{_esc(row['username'])}" if row["username"] else "no username"
        lines.append(
            f"<b>{display_num}.</b> #{row['id']} — {_esc(row['current_tg_name'])} ({uname})\n"
            f"    {_short_detail(row)}"
        )

    inline_kb = admin_page_inline_keyboard(
        status=status,
        page=page,
        total_pages=total_pages,
        item_count=len(rows),
    )
    return "\n".join(lines), inline_kb


def _build_user_page_payload(user_id: int, bucket: str, page: int = 1):
    title, statuses = USER_BUCKETS.get(bucket, ("Requests", ["new", "processing"]))
    total_count = count_user_requests_by_statuses(user_id=user_id, statuses=statuses)
    if total_count == 0:
        return f"You have no {_esc(title)} requests.", None

    total_pages = max(1, math.ceil(total_count / PAGE_SIZE))
    page = max(1, min(page, total_pages))
    rows = get_user_requests_page(
        user_id=user_id,
        statuses=statuses,
        page=page,
        page_size=PAGE_SIZE,
    )

    start_num = (page - 1) * PAGE_SIZE + 1
    lines = [
        f"<b>{_esc(title)}</b> (Page <b>{page}/{total_pages}</b> | Total: <b>{total_count}</b>)\n"
    ]
    for offset, row in enumerate(rows):
        display_num = start_num + offset
        lines.append(
            f"<b>{display_num}.</b> #{row['id']} — {_short_detail(row)}\n"
            f"    Status: <b>{_esc(row['status'].upper())}</b>"
        )

    inline_kb = user_page_inline_keyboard(
        bucket=bucket,
        page=page,
        total_pages=total_pages,
        item_count=len(rows),
    )
    return "\n".join(lines), inline_kb


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    upsert_user(user.id, user.username, user.full_name)
    context.user_data.clear()

    if is_admin(user.id):
        await update.message.reply_text(
            "Welcome Admin to <b>FGSS D.A Contact</b>.\n"
            "Tap <b>💬 New Message</b> to view incoming user requests.",
            reply_markup=admin_main_keyboard(),
            parse_mode="HTML",
        )
    else:
        await update.message.reply_text(
            "Welcome to <b>FGSS D.A Contact</b>.\n"
            "Tap <b>👨‍🎓 Edit Profile</b> to update your Picture or Name, "
            "or check <b>⏳ Processing</b> and <b>✅ Approved</b>.",
            reply_markup=user_main_keyboard(),
            parse_mode="HTML",
        )


async def _send_admin_page(update: Update, status: str, page: int = 1):
    if not update.message:
        return
    text, inline_kb = _build_admin_page_payload(status=status, page=page)
    await update.message.reply_text(
        text,
        reply_markup=inline_kb,
        parse_mode="HTML",
    )


async def _send_user_page(update: Update, user_id: int, bucket: str, page: int = 1):
    if not update.message:
        return
    text, inline_kb = _build_user_page_payload(user_id=user_id, bucket=bucket, page=page)
    await update.message.reply_text(
        text,
        reply_markup=inline_kb,
        parse_mode="HTML",
    )


async def callback_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    if not query or not query.data or not user:
        return

    try:
        parts = query.data.split(":")

        # --- USER PAGINATION CALLBACKS: upg:nav:<bucket>:<page> or upg:pick:<bucket>:<page>:<slot_num> ---
        if parts[0] == "upg":
            if len(parts) == 4 and parts[1] == "nav":
                _, _, bucket, raw_page = parts
                target_page = int(raw_page)
                text, inline_kb = _build_user_page_payload(
                    user_id=user.id,
                    bucket=bucket,
                    page=target_page,
                )
                if query.message:
                    await query.edit_message_text(
                        text=text,
                        reply_markup=inline_kb,
                        parse_mode="HTML",
                    )
                await query.answer()
                return

            if len(parts) == 5 and parts[1] == "pick":
                _, _, bucket, raw_page, raw_slot = parts
                target_page = int(raw_page)
                slot_num = int(raw_slot)
                _, statuses = USER_BUCKETS.get(bucket, ("Requests", ["new", "processing"]))

                rows = get_user_requests_page(
                    user_id=user.id,
                    statuses=statuses,
                    page=target_page,
                    page_size=PAGE_SIZE,
                )
                if slot_num < 1 or slot_num > len(rows):
                    await query.answer("Item not found on this page.", show_alert=True)
                    return

                row = rows[slot_num - 1]
                card_text = _format_request_card(row, include_user=False)
                target_chat_id = query.message.chat_id if query.message else user.id

                await query.answer(f"Opening #{row['id']}...")

                if row["photo_file_id"]:
                    await context.bot.send_photo(
                        chat_id=target_chat_id,
                        photo=row["photo_file_id"],
                        caption=card_text,
                        parse_mode="HTML",
                    )
                else:
                    await context.bot.send_message(
                        chat_id=target_chat_id,
                        text=card_text,
                        parse_mode="HTML",
                    )
                return

        # --- ADMIN ONLY BELOW ---
        if not is_admin(user.id):
            await query.answer("Admin access required.", show_alert=True)
            return

        # --- ADMIN PAGINATION CALLBACKS: pg:nav:<status>:<page> or pg:pick:<status>:<page>:<slot_num> ---
        if parts[0] == "pg":
            if len(parts) == 4 and parts[1] == "nav":
                _, _, status, raw_page = parts
                target_page = int(raw_page)
                text, inline_kb = _build_admin_page_payload(status=status, page=target_page)
                if query.message:
                    await query.edit_message_text(
                        text=text,
                        reply_markup=inline_kb,
                        parse_mode="HTML",
                    )
                await query.answer()
                return

            if len(parts) == 5 and parts[1] == "pick":
                _, _, status, raw_page, raw_slot = parts
                target_page = int(raw_page)
                slot_num = int(raw_slot)

                rows = get_requests_page(status=status, page=target_page, page_size=PAGE_SIZE)
                if slot_num < 1 or slot_num > len(rows):
                    await query.answer("Item not found on this page.", show_alert=True)
                    return

                row = rows[slot_num - 1]
                card_text = _format_request_card(row, include_user=True)
                inline_kb = admin_request_inline_keyboard(row["id"], row["status"])
                target_chat_id = query.message.chat_id if query.message else user.id

                await query.answer(f"Opening #{row['id']}...")

                if row["photo_file_id"]:
                    await context.bot.send_photo(
                        chat_id=target_chat_id,
                        photo=row["photo_file_id"],
                        caption=card_text,
                        reply_markup=inline_kb,
                        parse_mode="HTML",
                    )
                else:
                    await context.bot.send_message(
                        chat_id=target_chat_id,
                        text=card_text,
                        reply_markup=inline_kb,
                        parse_mode="HTML",
                    )
                return

        # --- REQUEST ACTION CALLBACKS: req:<action>:<id> ---
        if len(parts) != 3 or parts[0] != "req":
            await query.answer()
            return

        action, raw_id = parts[1], parts[2]
        req_id = int(raw_id)
        req = get_request_by_id(req_id)
        if not req:
            await query.answer("Request not found.", show_alert=True)
            return

        if action == "processing":
            mark_request_processing(req_id)
            updated_req = get_request_by_id(req_id)
            new_text = _format_request_card(updated_req, include_user=True)
            new_kb = admin_request_inline_keyboard(req_id, "processing")

            if query.message and query.message.photo:
                await query.edit_message_caption(
                    caption=new_text,
                    reply_markup=new_kb,
                    parse_mode="HTML",
                )
            elif query.message:
                await query.edit_message_text(
                    text=new_text,
                    reply_markup=new_kb,
                    parse_mode="HTML",
                )

            await query.answer("Moved to ⏳ Processing")

            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"⏳ Your profile edit request <b>#{req_id}</b> is now <b>PROCESSING</b>.",
                    parse_mode="HTML",
                )
            except Exception:
                pass

        elif action == "approve":
            approve_request(req_id)
            updated_req = get_request_by_id(req_id)
            new_text = _format_request_card(updated_req, include_user=True)

            if query.message and query.message.photo:
                await query.edit_message_caption(
                    caption=new_text,
                    reply_markup=None,
                    parse_mode="HTML",
                )
            elif query.message:
                await query.edit_message_text(
                    text=new_text,
                    reply_markup=None,
                    parse_mode="HTML",
                )

            await query.answer("Marked as ✅ Approved")

            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"✅ Your profile edit request <b>#{req_id}</b> has been <b>APPROVED</b>.",
                    parse_mode="HTML",
                )
            except Exception:
                pass

    except Exception as exc:
        logger.exception("Error in callback_query_handler: %s", exc)
        try:
            await query.answer(f"Error: {exc}", show_alert=True)
        except Exception:
            pass


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.message
    if not user or not msg or not msg.text:
        return

    text = msg.text.strip()
    upsert_user(user.id, user.username, user.full_name)

    if text in ("❌ Cancel", "🔙 Back"):
        context.user_data.clear()
        kb = admin_main_keyboard() if is_admin(user.id) else user_main_keyboard()
        await msg.reply_text("Returned to main menu.", reply_markup=kb)
        return

    # --- ADMIN REPLY KEYBOARD ---
    if is_admin(user.id):
        if text == "💬 New Message":
            await _send_admin_page(update, status="new", page=1)
            return
        if text == "⏳ Processing Message":
            await _send_admin_page(update, status="processing", page=1)
            return
        if text == "✅ Approved Message":
            await _send_admin_page(update, status="approved", page=1)
            return

    # --- USER EDIT SUB-MENU SELECTION ---
    if text == "🖼️ Picture":
        context.user_data["edit_step"] = "awaiting_photo"
        await msg.reply_text(
            "Send the <b>🖼️ Picture</b> you want for your profile:",
            reply_markup=cancel_keyboard(),
            parse_mode="HTML",
        )
        return

    if text == "👾 Name":
        context.user_data["edit_step"] = "awaiting_name"
        await msg.reply_text(
            "Enter the new <b>👾 Name</b> you want for your profile:",
            reply_markup=cancel_keyboard(),
            parse_mode="HTML",
        )
        return

    # --- USER AWAITING NAME INPUT ---
    if context.user_data.get("edit_step") == "awaiting_name":
        context.user_data.clear()
        req_id = create_profile_request(
            user_id=user.id,
            username=user.username,
            current_tg_name=user.full_name,
            edit_type="name",
            requested_name=text,
            photo_file_id=None,
        )
        await _finalize_user_request(
            update,
            req_id=req_id,
            summary=f"👾 Name: <b>{_esc(text)}</b>",
        )
        return

    if context.user_data.get("edit_step") == "awaiting_photo":
        await msg.reply_text(
            "Please send a <b>photo</b> (not text), or tap <b>❌ Cancel</b>.",
            reply_markup=cancel_keyboard(),
            parse_mode="HTML",
        )
        return

    # --- USER MAIN REPLY KEYBOARD ---
    if text == "👨‍🎓 Edit Profile":
        context.user_data.clear()
        await msg.reply_text(
            "What do you want to edit?",
            reply_markup=edit_profile_keyboard(),
        )
        return

    if text == "⏳ Processing":
        await _send_user_page(update, user_id=user.id, bucket="proc", page=1)
        return

    if text == "✅ Approved":
        await _send_user_page(update, user_id=user.id, bucket="app", page=1)
        return

    await msg.reply_text(
        "Please use the keyboard buttons below.",
        reply_markup=admin_main_keyboard() if is_admin(user.id) else user_main_keyboard(),
    )


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.message
    if not user or not msg or not msg.photo:
        return

    upsert_user(user.id, user.username, user.full_name)

    if context.user_data.get("edit_step") != "awaiting_photo":
        await msg.reply_text(
            "Tap <b>👨‍🎓 Edit Profile</b> -> <b>🖼️ Picture</b> first to submit a profile picture.",
            reply_markup=user_main_keyboard(),
            parse_mode="HTML",
        )
        return

    best_photo = msg.photo[-1]
    context.user_data.clear()

    req_id = create_profile_request(
        user_id=user.id,
        username=user.username,
        current_tg_name=user.full_name,
        edit_type="picture",
        requested_name=None,
        photo_file_id=best_photo.file_id,
    )
    await _finalize_user_request(
        update,
        req_id=req_id,
        summary="<b>🖼️ Profile Picture</b>",
    )


async def _finalize_user_request(
    update: Update,
    req_id: int,
    summary: str,
):
    if not update.message:
        return
    await update.message.reply_text(
        f"Request <b>#{req_id}</b> ({summary}) has been submitted.",
        reply_markup=user_main_keyboard(),
        parse_mode="HTML",
    )
