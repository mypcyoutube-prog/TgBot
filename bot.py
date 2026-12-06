
import os
import secrets
import logging
import threading
from datetime import datetime, timezone

import requests
from flask import Flask, request, jsonify

# =========================
# CONFIGURATION
# =========================

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
BASE_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")

API = f"https://api.telegram.org/bot{TOKEN}"

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("PYRA")

# RAM DATABASE
USERS = {}
DEVICES = {}
SESSIONS = {}
PENDING = {}
EVENTS = []

LOCK = threading.RLock()


def now():
    return datetime.now(timezone.utc).isoformat()


def api(method, data=None):
    response = requests.post(
        f"{API}/{method}",
        json=data or {},
        timeout=15
    )
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result.get("result")


def event(action, uid, device=None):
    EVENTS.append({
        "action": action,
        "user": uid,
        "device": device,
        "time": now()
    })
    del EVENTS[:-100]


def is_admin(uid):
    return uid == ADMIN_ID


def keyboard(rows):
    return {"inline_keyboard": rows}


def btn(text, data):
    return {"text": text, "callback_data": data}


def send(chat_id, text, markup=None):
    payload = {
        "chat_id": chat_id,
        "text": text
    }
    if markup:
        payload["reply_markup"] = markup

    return api("sendMessage", payload)


def edit(chat_id, message_id, text, markup=None):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text
    }
    if markup:
        payload["reply_markup"] = markup

    try:
        api("editMessageText", payload)
    except Exception:
        log.exception("Message edit failed")


def answer_callback(callback_id, text=""):
    try:
        api("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": text
        })
    except Exception:
        log.exception("Callback answer failed")


# =========================
# MENUS
# =========================

def user_menu():
    return keyboard([
        [btn("➕ Register Device", "register")],
        [btn("💻 My Devices", "mydevices")],
        [btn("🛡 Permissions", "permissions")],
        [btn("🔴 ALL PERMISSIONS OFF", "alloff")]
    ])


def admin_menu():
    return keyboard([
        [
            btn("📊 Dashboard", "dashboard"),
            btn("👥 Users", "users")
        ],
        [
            btn("💻 Devices", "devices"),
            btn("🟢 Sessions", "sessions")
        ],
        [btn("📜 Activity Logs", "logs")]
    ])


# =========================
# COMMAND HANDLER
# =========================

def handle_message(message):
    uid = message["from"]["id"]
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip()

    if not is_admin(uid):
        USERS.setdefault(uid, {
            "username": message["from"].get("username", "Unknown"),
            "joined": now()
        })

    if text == "/start":
        if is_admin(uid):
            send(
                chat_id,
                "🛡 PYRA ADMIN PANEL\n\nWelcome Admin!",
                admin_menu()
            )
        else:
            send(
                chat_id,
                "🟢 PYRA USER PANEL\n\n"
                "নিজের Device নিবন্ধন ও Privacy Settings পরিচালনা করুন।",
                user_menu()
            )
        return

    if text.startswith("/register"):
        if is_admin(uid):
            send(chat_id, "Admin account দিয়ে Device register করা যাবে না।")
            return

        parts = text.split(maxsplit=1)

        if len(parts) != 2:
            send(chat_id, "ব্যবহার:\n/register MyComputer")
            return

        name = parts[1][:50]
        device_id = secrets.token_hex(4).upper()

        with LOCK:
            DEVICES[device_id] = {
                "owner": uid,
                "name": name,
                "registered": now(),
                "permissions": {
                    "camera": False,
                    "screenshot": False,
                    "recording": False
                }
            }

            event("DEVICE_REGISTERED", uid, device_id)

        send(
            chat_id,
            f"✅ DEVICE REGISTERED\n\n"
            f"Name: {name}\n"
            f"ID: {device_id}\n"
            f"Status: Registered (not connected to a device agent)"
        )
        return

    if text == "/status":
        if not is_admin(uid):
            send(chat_id, "Admin access required.")
            return

        send(
            chat_id,
            f"PYRA STATUS\n\n"
            f"Users: {len(USERS)}\n"
            f"Devices: {len(DEVICES)}\n"
            f"Active Sessions: {sum(SESSIONS.values())}"
        )
        return

    if text == "/help":
        send(
            chat_id,
            "/start - Main menu\n"
            "/register NAME - Register a device\n"
            "/status - Admin status"
        )


# =========================
# CALLBACK HANDLER
# =========================

def handle_callback(query):
    uid = query["from"]["id"]
    chat_id = query["message"]["chat"]["id"]
    message_id = query["message"]["message_id"]
    callback_id = query["id"]
    data = query["data"]

    answer_callback(callback_id)

    # USER ROUTES

    if data == "home":
        edit(
            chat_id, message_id,
            "PYRA MAIN MENU",
            admin_menu() if is_admin(uid) else user_menu()
        )
        return

    if data == "register":
        edit(
            chat_id, message_id,
            "Device register করতে লিখুন:\n/register MyComputer"
        )
        return

    if data == "mydevices":
        owned = [
            (did, d) for did, d in DEVICES.items()
            if d["owner"] == uid
        ]

        lines = ["💻 MY DEVICES\n"]

        for did, device in owned:
            lines.append(
                f"ID: {did}\n"
                f"Name: {device['name']}\n"
                f"Registration: Complete\n"
            )

        edit(
            chat_id, message_id,
            "\n".join(lines) if owned else "কোনো Device নিবন্ধিত নেই।",
            keyboard([[btn("⬅️ Back", "home")]])
        )
        return

    if data == "permissions":
        owned = [
            (did, d) for did, d in DEVICES.items()
            if d["owner"] == uid
        ]

        lines = ["🛡 PERMISSIONS\n"]

        for did, device in owned:
            lines.append(f"{device['name']} ({did})")
            for key, value in device["permissions"].items():
                lines.append(f"{key}: {'ON' if value else 'OFF'}")

        edit(
            chat_id, message_id,
            "\n".join(lines) if owned else "কোনো Device নেই।",
            keyboard([
                [btn("🔴 ALL OFF", "alloff")],
                [btn("⬅️ Back", "home")]
            ])
        )
        return

    if data == "alloff":
        with LOCK:
            for did, device in DEVICES.items():
                if device["owner"] == uid:
                    for key in device["permissions"]:
                        device["permissions"][key] = False

                    SESSIONS[did] = False
                    PENDING.pop(did, None)
                    event("ALL_PERMISSIONS_OFF", uid, did)

        edit(
            chat_id, message_id,
            "🔴 ALL PERMISSIONS OFF\n\n"
            "সব নিবন্ধিত Device-এর Permission Flag বন্ধ করা হয়েছে।\n"
            "সব Pending Session Request বাতিল হয়েছে।",
            keyboard([[btn("⬅️ Main Menu", "home")]])
        )
        return

    # ADMIN ACCESS CONTROL

    if not is_admin(uid):
        answer_callback(callback_id, "Admin access denied.")
        return

    if data == "dashboard":
        edit(
            chat_id, message_id,
            "📊 PYRA DASHBOARD\n\n"
            f"Users: {len(USERS)}\n"
            f"Devices: {len(DEVICES)}\n"
            f"Sessions: {sum(SESSIONS.values())}",
            admin_menu()
        )
        return

    if data == "users":
        lines = ["👥 USERS\n"]

        for user_id, user in USERS.items():
            lines.append(
                f"{user_id} | @{user['username']}"
            )

        edit(
            chat_id, message_id,
            "\n".join(lines) if USERS else "No users.",
            admin_menu()
        )
        return

    if data == "devices":
        rows = []
        lines = ["💻 DEVICES\n"]

        for did, device in DEVICES.items():
            lines.append(
                f"{did} | {device['name']} | Owner: {device['owner']}"
            )
            rows.append([
                btn(f"Request Session: {did}", f"request:{did}")
            ])

        rows.append([btn("⬅️ Back", "home")])

        edit(
            chat_id, message_id,
            "\n".join(lines) if DEVICES else "No devices.",
            keyboard(rows)
        )
        return

    if data.startswith("request:"):
        did = data.split(":", 1)[1]
        device = DEVICES.get(did)

        if not device:
            edit(chat_id, message_id, "Device not found.")
            return

        PENDING[did] = uid
        SESSIONS[did] = False

        owner = device["owner"]

        send(
            owner,
            f"🔐 SESSION REQUEST\n\n"
            f"Device: {device['name']}\n"
            f"Admin requests a visible support session.\n\n"
            f"আপনি কি এই Session অনুমোদন করবেন?",
            keyboard([
                [btn("✅ Accept Session", f"accept:{did}")],
                [btn("❌ Reject Session", f"reject:{did}")]
            ])
        )

        edit(
            chat_id, message_id,
            "Session request পাঠানো হয়েছে।\n"
            "User-এর অনুমোদনের অপেক্ষায়।",
            admin_menu()
        )
        return

    if data.startswith("accept:") or data.startswith("reject:"):
        did = data.split(":", 1)[1]
        device = DEVICES.get(did)

        if not device or device["owner"] != uid:
            edit(chat_id, message_id, "Access denied.")
            return

        if did not in PENDING:
            edit(chat_id, message_id, "Request expired or cancelled.")
            return

        admin_id = PENDING.pop(did)

        if data.startswith("accept:"):
            SESSIONS[did] = True
            event("SESSION_CONSENTED", uid, did)
            result = "User accepted the support session."
            user_result = "Session approved."
        else:
            SESSIONS[did] = False
            event("SESSION_REJECTED", uid, did)
            result = "User rejected the support session."
            user_result = "Session rejected."

        send(admin_id, result)
        edit(chat_id, message_id, user_result)
        return

    if data == "sessions":
        lines = ["🟢 SESSION STATUS\n"]

        for did, active in SESSIONS.items():
            lines.append(f"{did}: {'ON' if active else 'OFF'}")

        edit(
            chat_id, message_id,
            "\n".join(lines) if SESSIONS else "No sessions.",
            admin_menu()
        )
        return

    if data == "logs":
        lines = ["📜 RECENT ACTIVITY\n"]

        for item in EVENTS[-20:]:
            lines.append(
                f"{item['action']} | "
                f"{item['user']} | {item['time']}"
            )

        edit(
            chat_id, message_id,
            "\n".join(lines),
            admin_menu()
        )
        return


# =========================
# WEBHOOK ENDPOINT
# =========================

@app.route("/", methods=["GET"])
def health():
    return jsonify({
        "service": "PYRA",
        "status": "online"
    })


@app.route("/webhook", methods=["POST"])
def webhook():
    supplied_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not secrets.compare_digest(
        supplied_secret, WEBHOOK_SECRET
    ):
        return jsonify({"error": "Unauthorized"}), 403

    update = request.get_json(silent=True) or {}

    try:
        if "message" in update:
            handle_message(update["message"])

        elif "callback_query" in update:
            handle_callback(update["callback_query"])

    except Exception:
        log.exception("Update processing failed")

    return jsonify({"ok": True})


# =========================
# WEBHOOK SETUP
# =========================

def setup_webhook():
    url = f"{BASE_URL}/webhook"

    api("setWebhook", {
        "url": url,
        "secret_token": WEBHOOK_SECRET,
        "allowed_updates": ["message", "callback_query"],
        "drop_pending_updates": False
    })

    log.info("PYRA webhook configured: %s", url)


if __name__ == "__main__":
    setup_webhook()

    port = int(os.environ.get("PORT", "10000"))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False
    )
