import os
import json
import time
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
import httpx

# ========== 配置 ==========
TOKEN = "9157903788:AAFKeitDV1gcus9zEJKmfhsnJRCVwkw86R8"
BOT_USERNAME = "Crissxvc_bot"
CHANNEL_ID = -1004361921585
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
KV_URL = os.environ.get("KV_REST_API_URL")
KV_TOKEN = os.environ.get("KV_REST_API_TOKEN")

# ========== Vercel KV REST 封装 ==========
async def kv_get(key: str):
    if not KV_URL or not KV_TOKEN:
        return None
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{KV_URL}/get/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"}
        )
        return r.json().get("result")

async def kv_set(key: str, value: str):
    if not KV_URL or not KV_TOKEN:
        return
    async with httpx.AsyncClient() as client:
        await client.post(
            f"{KV_URL}/set/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"},
            json={"value": value}
        )

async def kv_incr(key: str):
    if not KV_URL or not KV_TOKEN:
        return 0
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{KV_URL}/incr/{key}",
            headers={"Authorization": f"Bearer {KV_TOKEN}"}
        )
        return r.json().get("result", 0)

# ========== 检查频道成员 ==========
async def is_in_channel(user_id: int, bot) -> bool:
    try:
        member = await bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return False

# ========== 邀请链接 ==========
def invite_link(user_id: int) -> str:
    return f"https://t.me/{BOT_USERNAME}?start={user_id}"

# ========== /start ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id

    # 邀请参数解析
    if context.args:
        arg = context.args[0]
        if arg.isdigit():
            inviter_id = int(arg)
            if inviter_id != user_id:
                invited_key = f"invited:{user_id}"
                already = await kv_get(invited_key)
                if not already:
                    await kv_set(invited_key, str(inviter_id))
                    await kv_incr(f"invites:{inviter_id}")

    # 强制频道检查
    if not await is_in_channel(user_id, context.bot):
        await update.message.reply_text(
            f"⚠️ 请先加入频道后才能使用本 Bot。\n"
            f"加入后再次发送 /start。"
        )
        return

    keyboard = [[InlineKeyboardButton("🔑 Key Al", callback_data="get_key")]]
    await update.message.reply_text(
        "✅ 验证通过！点击下方按钮领取 Key。\n\n"
        f"你的专属邀请链接：\n{invite_link(user_id)}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ========== Key Al ==========
async def get_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    now = time.time()

    # 检查现有 Key
    existing = await kv_get(f"key:{user_id}")
    if existing:
        data = json.loads(existing)
        if data["expire_at"] > now:
            remain = int((data["expire_at"] - now) / 60)
            await query.edit_message_text(
                f"你已有一个有效 Key：`{data['code']}`\n"
                f"剩余有效期：约 {remain} 分钟"
            )
            return

    # 检查邀请人数
    count_str = await kv_get(f"invites:{user_id}")
    count = int(count_str) if count_str else 0

    if count < 10:
        await query.edit_message_text(
            f"❌ 邀请人数不足。\n当前：{count}/10\n\n"
            f"你的专属邀请链接：\n{invite_link(user_id)}\n\n"
            f"每邀请 1 人点击链接并启动 Bot，计数 +1。"
        )
        return

    # 生成 1 小时 Key
    key_code = f"KEY-{user_id}-{int(now)}"
    expire_at = now + 3600
    await kv_set(f"key:{user_id}", json.dumps({
        "code": key_code,
        "expire_at": expire_at
    }))

    await query.edit_message_text(
        f"✅ Key 发放成功！\n\n"
        f"Key：`{key_code}`\n"
        f"有效期：1 小时（至 {datetime.fromtimestamp(expire_at).strftime('%H:%M:%S')}）"
    )

# ========== FastAPI ==========
app = FastAPI()
ptb_app = Application.builder().token(TOKEN).build()
ptb_app.add_handler(CommandHandler("start", start))
ptb_app.add_handler(CallbackQueryHandler(get_key, pattern="get_key"))

@app.on_event("startup")
async def startup():
    await ptb_app.initialize()

@app.on_event("shutdown")
async def shutdown():
    await ptb_app.shutdown()

@app.post("/webhook")
async def webhook(request: Request):
    if WEBHOOK_SECRET:
        secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        if secret != WEBHOOK_SECRET:
            raise HTTPException(status_code=403, detail="Forbidden")

    data = await request.json()
    update = Update.de_json(data, ptb_app.bot)
    await ptb_app.process_update(update)
    return {"ok": True}

@app.get("/health")
def health():
    return {"status": "ok"}
