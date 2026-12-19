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
    get_oldest_request_by_status,
    count_user_requests_by_statuses,
    get_user_requests_page,
    get_request_by_id,
    mark_request_processing,
    approve_request,
    reject_request,
)
from keyboards import (
    user_main_keyboard,
    edit_profile_keyboard,
    admin_main_keyboard,
    cancel_keyboard,
    admin_page_inline_keyboard,
    user_page_inline_keyboard,
    admin_request_inline_keyboard,
    reject_confirm_inline_keyboard,
)

logger = logging.getLogger(__name__)

PAGE_SIZE = 5
MAX_CAPTION_LEN = 1024

STATUS_TITLES = {
    "new": "💬 New Messages",
    "processing": "⏳ Processing Messages",
    "approved": "✅ Approved Messages",
    "rejected": "❌ Rejected Messages"
}

USER_BUCKETS = {
    "proc": ("⏳ Processing", ["new", "processing"]),
    "app": ("✅ Approved", ["approved"]),
    "rej": ("❌ Rejected", ["rejected"])
}


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in ADMIN_IDS


def _esc(val: str | None) -> str:
    return html.escape(val or "")


def _short_detail(row) -> str:
    da_part = f" [DA ID: {_esc(row['da_id'])}]" if row["da_id"] else ""
    if row["edit_type"] == "picture":
        return f"🖼️ Profile Picture{da_part}"
    if row["edit_type"] == "both":
        return f"🍶 Both (👾 {_esc(row['requested_name'])} + 🖼️ Picture){da_part}"
    return f"👾 Name: {_esc(row['requested_name'])}{da_part}"


def _format_request_card(row, include_user: bool = False) -> str:
    da_id = row["da_id"] if "da_id" in row.keys() and row["da_id"] else "-"
    edit_type = row["edit_type"]

    if edit_type == "picture":
        change_lines = ["Requested Change: <b>🖼️ Profile Picture</b>"]
    elif edit_type == "both":
        change_lines = [
            "Requested Change: <b>🍶 Both</b>",
            f"Requested Name: <b>👾 {_esc(row['requested_name'])}</b>",
        ]
    else:
        change_lines = [
            "Requested Change: <b>👾 Name</b>",
            f"Requested Name: <b>👾 {_esc(row['requested_name'])}</b>",
        ]

    note_line = f"\nAdmin Note: {_esc(row['admin_note'])}" if row["admin_note"] else ""

    lines = [
        f"Request #{row['id']}",
        f"Status: <b>{_esc(row['status'].upper())}</b>",
        f"DA ID: <code>{_esc(da_id)}</code>",
    ]

    if include_user:
        uname = f"@{_esc(row['username'])}" if row["username"] else "no username"
        lines.extend([
            f"TG Name : {_esc(row['current_tg_name'])}",
            f"TG Username: {_esc(uname)}",
            f"TG ID: <code>{row['user_id']}</code>",
        ])

    lines.extend(change_lines)
    lines.append(f"Updated: {_esc(row['updated_at'])}")

    return "\n".join(lines) + note_line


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
    title, statuses = USER_BUCKETS.get(bucket, ("⏳ Processing", ["new", "processing"]))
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


async def _send_request_detail(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    row,
    include_user: bool,
    reply_markup=None,
):
    card_text = _format_request_card(row, include_user=include_user)
    if row["photo_file_id"]:
        try:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=row["photo_file_id"],
                caption=card_text[:MAX_CAPTION_LEN],
                reply_markup=reply_markup,
                parse_mode="HTML",
            )
            return
        except Exception as exc:
            logger.warning(
                "send_photo failed for request #%s, falling back to text: %s",
                row["id"],
                exc,
            )
            card_text = f"{card_text}\n<i>(Photo could not be loaded)</i>"

    await context.bot.send_message(
        chat_id=chat_id,
        text=card_text,
        reply_markup=reply_markup,
        parse_mode="HTML",
    )


async def _send_next_new_request(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    next_row = get_oldest_request_by_status("new")
    if not next_row:
        await context.bot.send_message(
            chat_id=chat_id,
            text="No more new messages.",
            reply_markup=admin_main_keyboard(),
        )
        return

    inline_kb = admin_request_inline_keyboard(next_row["id"], next_row["status"])
    await _send_request_detail(
        context=context,
        chat_id=chat_id,
        row=next_row,
        include_user=True,
        reply_markup=inline_kb,
    )


async def _edit_request_message(query, text: str, reply_markup=None):
    if not query.message:
        return
    if query.message.photo:
        await query.edit_message_caption(
            caption=text[:MAX_CAPTION_LEN],
            reply_markup=reply_markup,
            parse_mode="HTML",
        )
    else:
        await query.edit_message_text(
            text=text,
            reply_markup=reply_markup,
            parse_mode="HTML",
        )


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    upsert_user(user.id, user.username, user.full_name)
    context.user_data.clear()

    if is_admin(user.id):
        await update.message.reply_text(
            "Welcome Admin to <b>FGSS D.A Contact</b>.\n"
            "Tap <b>💬 New Message</b> to review incoming user requests one by one.",
            reply_markup=admin_main_keyboard(),
            parse_mode="HTML",
        )
    else:
        await update.message.reply_text(
            "Welcome to <b>FGSS D.A Contact</b>.\n"
            "Tap <b>👨‍🎓 Edit Profile</b> to update your Picture, Name, or Both, "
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

    logger.info("Callback from user=%s: %s", user.id, query.data)

    try:
        parts = query.data.split(":")

        # --- USER PAGINATION CALLBACKS ---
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
                _, statuses = USER_BUCKETS.get(bucket, ("⏳ Processing", ["new", "processing"]))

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
                target_chat_id = query.message.chat_id if query.message else user.id
                await query.answer(f"Opening #{row['id']}...")
                await _send_request_detail(
                    context=context,
                    chat_id=target_chat_id,
                    row=row,
                    include_user=False,
                    reply_markup=None,
                )
                return

        # --- ADMIN ONLY BELOW ---
        if not is_admin(user.id):
            await query.answer("Admin access required.", show_alert=True)
            return

        # --- ADMIN PAGINATION CALLBACKS (for Approved list) ---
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
                inline_kb = admin_request_inline_keyboard(row["id"], row["status"])
                target_chat_id = query.message.chat_id if query.message else user.id
                await query.answer(f"Opening #{row['id']}...")
                await _send_request_detail(
                    context=context,
                    chat_id=target_chat_id,
                    row=row,
                    include_user=True,
                    reply_markup=inline_kb,
                )
                return

        # --- REJECT CONFIRMATION CALLBACKS: rej:<action>:<id> ---
        if parts[0] == "rej" and len(parts) == 3:
            action, raw_id = parts[1], parts[2]
            req_id = int(raw_id)
            target_chat_id = query.message.chat_id if query.message else user.id

            if action == "cancel":
                context.user_data.pop("reject_req_id", None)
                context.user_data.pop("reject_reason", None)
                context.user_data.pop("awaiting_reject_reason", None)
                await query.answer("Rejection cancelled.")
                if query.message:
                    try:
                        await query.message.delete()
                    except Exception as exc:
                        logger.warning("Could not delete reject review #%s: %s", query.message.message_id, exc)
                await context.bot.send_message(
                    chat_id=target_chat_id,
                    text="Rejection cancelled. Returned to main menu.",
                    reply_markup=admin_main_keyboard(),
                )
                return

            if action == "confirm":
                req = get_request_by_id(req_id)
                if not req:
                    await query.answer("Request not found.", show_alert=True)
                    return

                reason = context.user_data.get("reject_reason")
                if not reason or context.user_data.get("reject_req_id") != req_id:
                    reason = "No reason provided."

                reject_request(req_id, admin_note=reason)
                context.user_data.pop("reject_req_id", None)
                context.user_data.pop("reject_reason", None)
                context.user_data.pop("awaiting_reject_reason", None)

                await query.answer("Rejected! Loading next...")

                if query.message:
                    try:
                        await query.message.delete()
                    except Exception as exc:
                        logger.warning("Could not delete reject review #%s: %s", query.message.message_id, exc)

                try:
                    await context.bot.send_message(
                        chat_id=req["user_id"],
                        text=(
                            f"❌ Your profile edit request <b>#{req_id}</b> has been <b>REJECTED</b>.\n"
                            f"Reason: <b>{_esc(reason)}</b>"
                        ),
                        parse_mode="HTML",
                    )
                except Exception:
                    pass

                await _send_next_new_request(context=context, chat_id=target_chat_id)
                return

        # --- REQUEST ACTION CALLBACKS: req:<action>:<id> ---
        if len(parts) != 3 or parts[0] != "req":
            await query.answer()
            return

        action, raw_id = parts[1], parts[2]
        target_chat_id = query.message.chat_id if query.message else user.id

        if action == "back":
            await query.answer("Returned to main menu.")
            if query.message:
                try:
                    await query.message.delete()
                except Exception as exc:
                    logger.warning("Could not delete message #%s: %s", query.message.message_id, exc)
            await context.bot.send_message(
                chat_id=target_chat_id,
                text="Returned to main menu.",
                reply_markup=admin_main_keyboard(),
            )
            return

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
            await _edit_request_message(query, new_text, reply_markup=new_kb)
            await query.answer("Moved to ⏳ Processing")

        elif action == "approve":
            approve_request(req_id)
            await query.answer("Approved! Loading next...")

            if query.message:
                try:
                    await query.message.delete()
                except Exception as exc:
                    logger.warning("Could not delete message #%s: %s", query.message.message_id, exc)

            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"✅ Your profile edit request <b>#{req_id}</b> has been <b>APPROVED</b>.",
                    parse_mode="HTML",
                )
            except Exception:
                pass

            await _send_next_new_request(context=context, chat_id=target_chat_id)

        elif action == "reject":
            context.user_data["awaiting_reject_reason"] = True
            context.user_data["reject_req_id"] = req_id
            context.user_data.pop("reject_reason", None)
            await query.answer("Enter rejection reason.")
            await context.bot.send_message(
                chat_id=target_chat_id,
                text=f"Enter the reason for rejecting Request <b>#{req_id}</b>:",
                reply_markup=cancel_keyboard(),
                parse_mode="HTML",
            )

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
        if context.user_data.get("awaiting_reject_reason"):
            req_id = context.user_data.get("reject_req_id")
            req = get_request_by_id(req_id) if req_id else None
            if not req:
                context.user_data.pop("awaiting_reject_reason", None)
                context.user_data.pop("reject_req_id", None)
                await msg.reply_text("Request not found.", reply_markup=admin_main_keyboard())
                return

            context.user_data["awaiting_reject_reason"] = False
            context.user_data["reject_reason"] = text

            da_id = req["da_id"] if "da_id" in req.keys() and req["da_id"] else "-"
            review_text = (
                f"⚠️ <b>Reject Review — Request #{req_id}</b>\n"
                f"DA ID: <code>{_esc(da_id)}</code>\n"
                f"User: {_esc(req['current_tg_name'])} (ID: <code>{req['user_id']}</code>)\n"
                f"Reason: <b>{_esc(text)}</b>\n\n"
                "Confirm rejection?"
            )
            await msg.reply_text(
                review_text,
                reply_markup=reject_confirm_inline_keyboard(req_id),
                parse_mode="HTML",
            )
            return

        if text == "💬 New Message":
            await _send_next_new_request(context=context, chat_id=msg.chat_id)
            return
          
        if text == "✅ Approved Message":
            await _send_admin_page(update, status="approved", page=1)
            return
          
        if text == "❌ Rejected Message":
            await _send_admin_page(update, status="rejected", page=1)
            return

    # --- USER EDIT SUB-MENU SELECTION (FIRST ASK DA ID) ---
    if text in ("🖼️ Picture", "👾 Name", "🍶 Both"):
        edit_type_map = {
            "🖼️ Picture": "picture",
            "👾 Name": "name",
            "🍶 Both": "both",
        }
        context.user_data.clear()
        context.user_data["edit_step"] = "awaiting_da_id"
        context.user_data["pending_edit_type"] = edit_type_map[text]
        await msg.reply_text(
            "Enter your <b>DA ID</b> (numbers only, given by Admin):",
            reply_markup=cancel_keyboard(),
            parse_mode="HTML",
        )
        return

    # --- USER AWAITING DA ID (ONLY NUMBERS) ---
    if context.user_data.get("edit_step") == "awaiting_da_id":
        if not text.isdigit():
            await msg.reply_text(
                "Please enter <b>numbers only</b> for your <b>DA ID</b>, or tap <b>❌ Cancel</b>.",
                reply_markup=cancel_keyboard(),
                parse_mode="HTML",
            )
            return

        context.user_data["da_id"] = text
        edit_type = context.user_data.get("pending_edit_type")

        if edit_type == "picture":
            context.user_data["edit_step"] = "awaiting_photo"
            await msg.reply_text(
                f"DA ID: <b>{_esc(text)}</b>\nNow send the <b>🖼️ Picture</b> you want for your profile:",
                reply_markup=cancel_keyboard(),
                parse_mode="HTML",
            )
        else:
            context.user_data["edit_step"] = "awaiting_name"
            await msg.reply_text(
                f"DA ID: <b>{_esc(text)}</b>\nNow enter the new <b>👾 Name</b> you want for your profile:",
                reply_markup=cancel_keyboard(),
                parse_mode="HTML",
            )
        return

    # --- USER AWAITING NAME INPUT ---
    if context.user_data.get("edit_step") == "awaiting_name":
        da_id = context.user_data.get("da_id")
        edit_type = context.user_data.get("pending_edit_type")

        if edit_type == "both":
            context.user_data["requested_name"] = text
            context.user_data["edit_step"] = "awaiting_photo"
            await msg.reply_text(
                f"DA ID: <b>{_esc(da_id)}</b> | Name: <b>{_esc(text)}</b>\n"
                "Now send the <b>🖼️ Picture</b> you want for your profile:",
                reply_markup=cancel_keyboard(),
                parse_mode="HTML",
            )
            return

        context.user_data.clear()
        req_id = create_profile_request(
            user_id=user.id,
            username=user.username,
            current_tg_name=user.full_name,
            edit_type="name",
            da_id=da_id,
            requested_name=text,
            photo_file_id=None,
        )
        await _finalize_user_request(
            update,
            req_id=req_id,
            summary=f"DA ID: <b>{_esc(da_id)}</b> | 👾 Name: <b>{_esc(text)}</b>",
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

    if text == "❌ Rejected":
        await _send_user_page(update, user_id=user.id, bucket="rej", page=1)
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
            "Tap <b>👨‍🎓 Edit Profile</b> -> <b>🖼️ Picture</b> (or <b>🍶 Both</b>) first.",
            reply_markup=user_main_keyboard(),
            parse_mode="HTML",
        )
        return

    best_photo = msg.photo[-1]
    da_id = context.user_data.get("da_id")
    edit_type = context.user_data.get("pending_edit_type") or "picture"
    requested_name = context.user_data.get("requested_name") if edit_type == "both" else None
    context.user_data.clear()

    req_id = create_profile_request(
        user_id=user.id,
        username=user.username,
        current_tg_name=user.full_name,
        edit_type=edit_type,
        da_id=da_id,
        requested_name=requested_name,
        photo_file_id=best_photo.file_id,
    )
    if edit_type == "both":
        summary = (
            f"DA ID: <b>{_esc(da_id)}</b> | <b>🍶 Both</b> "
            f"(👾 <b>{_esc(requested_name)}</b> + 🖼️ Picture)"
        )
    else:
        summary = f"DA ID: <b>{_esc(da_id)}</b> | <b>🖼️ Profile Picture</b>"

    await _finalize_user_request(
        update,
        req_id=req_id,
        summary=summary,
    )


async def _finalize_user_request(
    update: Update,
    req_id: int,
    summary: str,
):
    if not update.message:
        return
    await update.message.reply_text(
        f"Request <b>#{req_id}</b> ({summary}) has been submitted and is now in <b>⏳ Processing</b>.",
        reply_markup=user_main_keyboard(),
        parse_mode="HTML",
    )
