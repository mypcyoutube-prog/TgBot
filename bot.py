
import os
import asyncio
import secrets
import logging
from datetime import datetime, timezone

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("PYRA")

# Temporary RAM storage
USERS = {}
DEVICES = {}
SESSIONS = {}
EVENTS = []


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def is_admin(uid):
    return uid == ADMIN_ID and ADMIN_ID != 0


def add_event(action, uid, device=None):
    EVENTS.append({
        "action": action,
        "user": uid,
        "device": device,
        "time": timestamp()
    })
    del EVENTS[:-100]


def user_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "➕ Register Device", callback_data="register"
        )],
        [InlineKeyboardButton(
            "💻 My Devices", callback_data="mydevices"
        )],
        [InlineKeyboardButton(
            "🛡 Permissions", callback_data="permissions"
        )],
        [InlineKeyboardButton(
            "🔴 ALL PERMISSIONS OFF",
            callback_data="alloff"
        )]
    ])


def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📊 Dashboard", callback_data="dashboard"
            ),
            InlineKeyboardButton(
                "👥 Users", callback_data="users"
            )
        ],
        [
            InlineKeyboardButton(
                "💻 Devices", callback_data="devices"
            ),
            InlineKeyboardButton(
                "🟢 Sessions", callback_data="sessions"
            )
        ],
        [
            InlineKeyboardButton(
                "📜 Activity Logs", callback_data="logs"
            )
        ]
    ])


def main_keyboard(uid):
    return admin_keyboard() if is_admin(uid) else user_keyboard()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    USERS[user.id] = {
        "username": user.username or "Unknown",
        "joined": timestamp()
    }

    if is_admin(user.id):
        await update.message.reply_text(
            "🛡 PYRA ADMIN PANEL\n\nWelcome Admin!",
            reply_markup=admin_keyboard()
        )
    else:
        await update.message.reply_text(
            "🟢 PYRA USER PANEL\n\n"
            "নিজের Device নিবন্ধন ও Permission "
            "পরিচালনা করুন।",
            reply_markup=user_keyboard()
        )


async def register(update, context):
    uid = update.effective_user.id

    if not context.args:
        await update.message.reply_text(
            "ব্যবহার: /register MyComputer"
        )
        return

    name = " ".join(context.args)[:50]
    device_id = secrets.token_hex(4).upper()

    DEVICES[device_id] = {
        "owner": uid,
        "name": name,
        "online": False,
        "enrolled": False,
        "permissions": {
            "camera": False,
            "screenshot": False,
            "recording": False
        }
    }

    add_event("DEVICE_REGISTERED", uid, device_id)

    await update.message.reply_text(
        f"Device Registered!\n\n"
        f"ID: {device_id}\n"
        f"Name: {name}\n"
        f"Status: Registration only"
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    uid = q.from_user.id
    data = q.data

    if data == "home":
        await q.edit_message_text(
            "PYRA MAIN MENU",
            reply_markup=main_keyboard(uid)
        )
        return

    if data == "register":
        await q.edit_message_text(
            "Device নিবন্ধন করতে লিখুন:\n"
            "/register MyComputer"
        )
        return

    if data == "alloff":
        owned = [
            (did, d) for did, d in DEVICES.items()
            if d["owner"] == uid
        ]

        for did, device in owned:
            for permission in device["permissions"]:
                device["permissions"][permission] = False

            SESSIONS[did] = False
            add_event("ALL_PERMISSIONS_REVOKED", uid, did)

        await q.edit_message_text(
            "🔴 ALL PERMISSIONS OFF\n\n"
            "আপনার সব Device-এর Permission বন্ধ হয়েছে।\n"
            "সব Session বন্ধের অনুরোধ করা হয়েছে।",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "⬅️ Main Menu", callback_data="home"
                )]
            ])
        )
        return

    if data == "mydevices":
        owned = [
            (did, d) for did, d in DEVICES.items()
            if d["owner"] == uid
        ]

        text = "💻 MY DEVICES\n\n"

        for did, device in owned:
            text += (
                f"ID: {did}\n"
                f"Name: {device['name']}\n"
                f"Online: {device['online']}\n\n"
            )

        await q.edit_message_text(
            text or "কোনো Device নিবন্ধিত নেই।",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "⬅️ Back", callback_data="home"
                )]
            ])
        )
        return

    if data == "permissions":
        text = "🛡 PERMISSIONS\n\n"

        for did, d in DEVICES.items():
            if d["owner"] == uid:
                text += f"{d['name']} ({did})\n"

                for key, value in d["permissions"].items():
                    text += f"{key}: {'ON' if value else 'OFF'}\n"

        await q.edit_message_text(
            text or "কোনো Device নেই।",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "🔴 ALL OFF", callback_data="alloff"
                )],
                [InlineKeyboardButton(
                    "⬅️ Back", callback_data="home"
                )]
            ])
        )
        return

    # Admin-only routes
    if not is_admin(uid):
        await q.answer("Admin access denied.", show_alert=True)
        return

    if data == "dashboard":
        await q.edit_message_text(
            "📊 PYRA DASHBOARD\n\n"
            f"Users: {len(USERS)}\n"
            f"Devices: {len(DEVICES)}\n"
            f"Sessions: {sum(1 for s in SESSIONS.values() if s)}",
            reply_markup=admin_keyboard()
        )

    elif data == "users":
        text = "👥 USERS\n\n"

        for user_id, user in USERS.items():
            text += f"{user_id} | @{user['username']}\n"

        await q.edit_message_text(
            text or "No users.",
            reply_markup=admin_keyboard()
        )

    elif data == "devices":
        text = "💻 REGISTERED DEVICES\n\n"

        for did, device in DEVICES.items():
            text += (
                f"ID: {did}\n"
                f"Owner: {device['owner']}\n"
                f"Name: {device['name']}\n"
                f"Online: {device['online']}\n\n"
            )

        await q.edit_message_text(
            text or "No devices.",
            reply_markup=admin_keyboard()
        )

    elif data == "sessions":
        text = "🟢 SESSION STATUS\n\n"

        for did, active in SESSIONS.items():
            text += f"{did}: {'ON' if active else 'OFF'}\n"

        await q.edit_message_text(
            text or "No sessions.",
            reply_markup=admin_keyboard()
        )

    elif data == "logs":
        text = "📜 RECENT ACTIVITY\n\n"

        for event in EVENTS[-20:]:
            text += (
                f"{event['action']} | "
                f"{event['user']} | "
                f"{event['time']}\n"
            )

        await q.edit_message_text(
            text or "No activity.",
            reply_markup=admin_keyboard()
        )


async def status(update, context):
    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        f"PYRA ONLINE\n"
        f"Users: {len(USERS)}\n"
        f"Devices: {len(DEVICES)}"
    )


def main():
    if not TOKEN or not ADMIN_ID:
        raise RuntimeError(
            "BOT_TOKEN and ADMIN_ID are required."
        )

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("register", register))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CallbackQueryHandler(callback))

    log.info("PYRA Telegram Bot Started")

    app.run_polling()


if __name__ == "__main__":
    main()
