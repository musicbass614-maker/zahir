import os
import secrets
import string
import httpx
from fastapi import FastAPI, Request, HTTPException

app = FastAPI()
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "").lstrip("@")
KV_URL = os.getenv("KV_URL", "").rstrip("/")
KV_TOKEN = os.getenv("KV_TOKEN", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
KEY_SECONDS = int(os.getenv("KEY_SECONDS", "3600"))
INVITES_REQUIRED = int(os.getenv("INVITES_REQUIRED", "10"))

def required_channels():
    result = []
    for item in os.getenv("REQUIRED_CHANNELS", "").split(","):
        if "=" in item:
            chat_id, url = item.split("=", 1)
            result.append((chat_id.strip(), url.strip()))
        elif item.strip():
            result.append((item.strip(), "https://t.me/"))
    return result

async def redis_cmd(*parts):
    if not KV_URL or not KV_TOKEN:
        raise RuntimeError("KV_URL/KV_TOKEN eksik")
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(KV_URL, json=[str(x) for x in parts],
                              headers={"Authorization": f"Bearer {KV_TOKEN}"})
        r.raise_for_status()
        data = r.json()
        if data.get("error"):
            raise RuntimeError(data["error"])
        return data.get("result")

async def tg(method, payload=None):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN eksik")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
                              json=payload or {})
        r.raise_for_status()
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram API hatası"))
        return data.get("result")

async def send(chat_id, text, keyboard=None):
    body = {"chat_id": chat_id, "text": text}
    if keyboard:
        body["reply_markup"] = {"inline_keyboard": keyboard}
    await tg("sendMessage", body)

async def is_member(user_id):
    for chat_id, _ in required_channels():
        try:
            m = await tg("getChatMember", {"chat_id": chat_id, "user_id": user_id})
            if m.get("status") not in ("member", "administrator", "creator"):
                return False
        except Exception:
            return False
    return True

def join_keyboard():
    rows = [[{"text": "Kanala katıl", "url": url}] for _, url in required_channels()]
    rows.append([{"text": "Katıldım, kontrol et", "callback_data": "check_join"}])
    return rows

async def apply_pending_referral(user_id):
    inviter = await redis_cmd("GET", f"pending_ref:{user_id}")
    if inviter and inviter != user_id:
        already = await redis_cmd("GET", f"referred_by:{user_id}")
        if not already:
            await redis_cmd("SET", f"referred_by:{user_id}", inviter)
            await redis_cmd("SADD", f"referrals:{inviter}", user_id)
        await redis_cmd("DEL", f"pending_ref:{user_id}")

def make_key():
    alphabet = string.ascii_uppercase + string.digits
    return "CRISS-" + "".join(secrets.choice(alphabet) for _ in range(24))

async def menu(chat_id):
    await send(chat_id, "Hoş geldin! Bir işlem seç.",
        [[{"text": "🔑 Key al", "callback_data": "get_key"}],
         [{"text": "👥 Davet linkim", "callback_data": "my_link"}]])

async def start(message):
    user_id = str(message.get("from", {}).get("id", ""))
    chat_id = message.get("chat", {}).get("id")
    if not user_id or not chat_id:
        return
    parts = message.get("text", "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].startswith("ref_"):
        inviter = parts[1][4:]
        if inviter.isdigit() and inviter != user_id:
            if not await redis_cmd("GET", f"referred_by:{user_id}"):
                await redis_cmd("SET", f"pending_ref:{user_id}", inviter, "EX", 86400)

    if not await is_member(user_id):
        await send(chat_id, "Devam etmek için zorunlu kanallara katıl. Sonra kontrol et.", join_keyboard())
        return
    await apply_pending_referral(user_id)
    await menu(chat_id)

async def callback(query):
    data = query.get("data", "")
    user_id = str(query.get("from", {}).get("id", ""))
    chat_id = query.get("message", {}).get("chat", {}).get("id")
    await tg("answerCallbackQuery", {"callback_query_id": query.get("id")})

    if data == "check_join":
        if await is_member(user_id):
            await apply_pending_referral(user_id)
            await menu(chat_id)
        else:
            await send(chat_id, "Henüz tüm zorunlu kanallara katılmadın. Katıldıktan sonra tekrar kontrol et.", join_keyboard())
        return

    if data == "my_link":
        if not BOT_USERNAME:
            await send(chat_id, "BOT_USERNAME ortam değişkeni ayarlanmamış.")
            return
        link = f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
        count = int(await redis_cmd("SCARD", f"referrals:{user_id}") or 0)
        await send(chat_id, f"Kişisel davet linkin:\n{link}\n\nGeçerli davet: {count}/{INVITES_REQUIRED}\nDavetin sayılması için kişi linkten botu başlatmalı ve zorunlu kanallara katılmalı.")
        return

    if data == "get_key":
        if not await is_member(user_id):
            await send(chat_id, "Önce zorunlu kanallara katıl.", join_keyboard())
            return
        count = int(await redis_cmd("SCARD", f"referrals:{user_id}") or 0)
        if count < INVITES_REQUIRED:
            await send(chat_id, f"Key için {INVITES_REQUIRED} geçerli davet gerekiyor.\nMevcut: {count}/{INVITES_REQUIRED}")
            return
        active = await redis_cmd("GET", f"active_key:{user_id}")
        if active:
            await send(chat_id, f"Aktif key'in:\n{active}")
            return
        key = make_key()
        await redis_cmd("SET", f"active_key:{user_id}", key, "EX", KEY_SECONDS)
        await redis_cmd("SET", f"key_owner:{key}", user_id, "EX", KEY_SECONDS)
        await send(chat_id, f"Key'in:\n{key}\n\nGeçerlilik: {KEY_SECONDS // 60} dakika.")

async def process(update):
    if "message" in update and update["message"].get("text", "").startswith("/start"):
        await start(update["message"])
    elif "callback_query" in update:
        await callback(update["callback_query"])

@app.get("/")
async def health():
    return {"ok": True, "service": "telegram-bot-webhook"}

@app.post("/")
async def webhook(request: Request):
    if WEBHOOK_SECRET and request.headers.get("x-telegram-bot-api-secret-token") != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")
    update = await request.json()
    try:
        await process(update)
    except Exception as exc:
        print(f"Webhook error: {type(exc).__name__}: {exc}")
    return {"ok": True}
