import os
import secrets
import string
import httpx
from fastapi import FastAPI, Request, HTTPException

app = FastAPI()

# ========== Sabit ayarlar ==========
BOT_TOKEN = "9157903788:AAFKeitDV1gcus9zEJKmfhsnJRCVwkw86R8"
BOT_USERNAME = "Crissxvc_bot"
CHANNEL_ID = "-1004361921585"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")

# ========== Vercel KV (Redis) ==========
KV_URL = os.getenv("KV_REST_API_URL", "").rstrip("/")
KV_TOKEN = os.getenv("KV_REST_API_TOKEN", "")

# ========== İş kuralları ==========
KEY_SECONDS = int(os.getenv("KEY_SECONDS", "3600"))       # 1 saat
INVITES_REQUIRED = int(os.getenv("INVITES_REQUIRED", "10"))

# ========== KV REST yardımcıları ==========
async def kv_get(key: str):
    if not KV_URL or not KV_TOKEN:
        raise RuntimeError("KV_REST_API_URL / KV_REST_API_TOKEN eksik")
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{KV_URL}/get/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"}
        )
        return r.json().get("result")

async def kv_set(key: str, value: str, ex: int = None):
    if not KV_URL or not KV_TOKEN:
        raise RuntimeError("KV_REST_API_URL / KV_REST_API_TOKEN eksik")
    payload = {"value": value}
    if ex:
        payload["ex"] = ex
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(
            f"{KV_URL}/set/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"},
            json=payload
        )

async def kv_incr(key: str):
    if not KV_URL or not KV_TOKEN:
        raise RuntimeError("KV_REST_API_URL / KV_REST_API_TOKEN eksik")
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{KV_URL}/incr/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"}
        )
        return r.json().get("result", 0)

async def kv_del(key: str):
    if not KV_URL or not KV_TOKEN:
        raise RuntimeError("KV_REST_API_URL / KV_REST_API_TOKEN eksik")
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(
            f"{KV_URL}/del/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"}
        )

# ========== Telegram API ==========
async def tg(method: str, payload: dict = None):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN eksik")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            json=payload or {}
        )
        r.raise_for_status()
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram API hatası"))
        return data.get("result")

async def send(chat_id: int, text: str, keyboard=None):
    body = {"chat_id": chat_id, "text": text}
    if keyboard:
        body["reply_markup"] = {"inline_keyboard": keyboard}
    await tg("sendMessage", body)

async def is_member(user_id: int) -> bool:
    try:
        m = await tg("getChatMember", {"chat_id": CHANNEL_ID, "user_id": user_id})
        return m.get("status") in ("member", "administrator", "creator")
    except Exception:
        return False

def join_keyboard():
    return [
        [{"text": "Kanala katıl", "url": f"https://t.me/c/{CHANNEL_ID.lstrip('-100')}"}],
        [{"text": "Katıldım, kontrol et", "callback_data": "check_join"}]
    ]

# ========== Davet mantığı ==========
async def apply_pending_referral(user_id: str):
    inviter = await kv_get(f"pending_ref:{user_id}")
    if inviter and inviter != user_id:
        already = await kv_get(f"referred_by:{user_id}")
        if not already:
            await kv_set(f"referred_by:{user_id}", inviter)
            await kv_incr(f"invites:{inviter}")
        await kv_del(f"pending_ref:{user_id}")

def make_key() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "CRISS-" + "".join(secrets.choice(alphabet) for _ in range(24))

async def menu(chat_id: int):
    await send(
        chat_id,
        "Hoş geldin! Bir işlem seç.",
        [
            [{"text": "🔑 Key al", "callback_data": "get_key"}],
            [{"text": "👥 Davet linkim", "callback_data": "my_link"}]
        ]
    )

# ========== /start ==========
async def start(message: dict):
    user_id = str(message.get("from", {}).get("id", ""))
    chat_id = message.get("chat", {}).get("id")
    if not user_id or not chat_id:
        return

    parts = message.get("text", "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].startswith("ref_"):
        inviter = parts[1][4:]
        if inviter.isdigit() and inviter != user_id:
            if not await kv_get(f"referred_by:{user_id}"):
                await kv_set(f"pending_ref:{user_id}", inviter, ex=86400)

    if not await is_member(int(user_id)):
        await send(
            chat_id,
            "Devam etmek için zorunlu kanala katıl. Sonra 'Katıldım, kontrol et' butonuna bas.",
            join_keyboard()
        )
        return

    await apply_pending_referral(user_id)
    await menu(chat_id)

# ========== Buton işlemleri ==========
async def callback(query: dict):
    data = query.get("data", "")
    user_id = str(query.get("from", {}).get("id", ""))
    chat_id = query.get("message", {}).get("chat", {}).get("id")
    await tg("answerCallbackQuery", {"callback_query_id": query.get("id")})

    if data == "check_join":
        if await is_member(int(user_id)):
            await apply_pending_referral(user_id)
            await menu(chat_id)
        else:
            await send(chat_id, "Henüz kanala katılmadın. Katıldıktan sonra tekrar dene.", join_keyboard())
        return

    if data == "my_link":
        link = f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
        count = int(await kv_get(f"invites:{user_id}") or 0)
        await send(
            chat_id,
            f"Kişisel davet linkin:\n{link}\n\n"
            f"Geçerli davet: {count}/{INVITES_REQUIRED}\n"
            f"Davetin sayılması için kişi linkten botu başlatmalı ve zorunlu kanala katılmalı."
        )
        return

    if data == "get_key":
        if not await is_member(int(user_id)):
            await send(chat_id, "Önce zorunlu kanala katıl.", join_keyboard())
            return

        count = int(await kv_get(f"invites:{user_id}") or 0)
        if count < INVITES_REQUIRED:
            await send(
                chat_id,
                f"Key için {INVITES_REQUIRED} geçerli davet gerekiyor.\nMevcut: {count}/{INVITES_REQUIRED}"
            )
            return

        active = await kv_get(f"active_key:{user_id}")
        if active:
            await send(chat_id, f"Aktif key'in:\n{active}")
            return

        key = make_key()
        await kv_set(f"active_key:{user_id}", key, ex=KEY_SECONDS)
        await kv_set(f"key_owner:{key}", user_id, ex=KEY_SECONDS)
        await send(
            chat_id,
            f"Key'in:\n{key}\n\nGeçerlilik: {KEY_SECONDS // 60} dakika."
        )

# ========== Güncelleme işleme ==========
async def process(update: dict):
    if "message" in update and update["message"].get("text", "").startswith("/start"):
        await start(update["message"])
    elif "callback_query" in update:
        await callback(update["callback_query"])

# ========== HTTP uç noktaları ==========
@app.get("/")
async def health():
    return {"ok": True, "service": "crissxvc-bot"}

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
