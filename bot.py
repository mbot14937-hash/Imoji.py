import os
import re
import asyncio
import threading
from html import escape
from typing import List, Dict, Any

from flask import Flask
from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import Message, MessageEntity
from aiogram.filters import CommandStart, Command


# =========================================================
# CONFIG
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing!")



# =========================================================
# FLASK HEALTH SERVER
# =========================================================

app = Flask(__name__)


@app.get("/")
def home():
    return "Premium Emoji ID Bot is Running 🚀"


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "premium-emoji-id-bot"
    }


def run_flask():
    port = int(os.getenv("PORT", "8080"))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False
    )



# =========================================================
# TELEGRAM BOT
# =========================================================

router = Router()


# ---------------------------------------------------------
# Pack link detector
# ---------------------------------------------------------

PACK_REGEX = re.compile(
    r"(?:https?://)?t\.me/addemoji/([A-Za-z0-9_]+)"
)


# ---------------------------------------------------------
# Utility: split long messages
# ---------------------------------------------------------

MAX_MESSAGE_LENGTH = 3900


async def send_long_message(
    message: Message,
    text: str
):
    """
    Telegram message limit-এর কাছাকাছি গেলে
    automatic multiple message পাঠাবে।
    """

    if len(text) <= MAX_MESSAGE_LENGTH:
        await message.answer(
            text,
            parse_mode="HTML"
        )
        return

    chunks = []

    while text:
        if len(text) <= MAX_MESSAGE_LENGTH:
            chunks.append(text)
            break

        cut = text.rfind("\n", 0, MAX_MESSAGE_LENGTH)

        if cut <= 0:
            cut = MAX_MESSAGE_LENGTH

        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")

    for chunk in chunks:
        await message.answer(
            chunk,
            parse_mode="HTML"
        )



# =========================================================
# CUSTOM EMOJI ENTITY EXTRACTOR
# =========================================================

def extract_custom_emojis(
    text: str,
    entities: List[MessageEntity] | None
) -> List[Dict[str, Any]]:
    """
    Message text-এর entities থেকে
    Telegram custom emoji বের করে।

    Return:
    [
        {
            "id": "...",
            "emoji": "🔥",
            "offset": 10,
            "length": 2
        }
    ]
    """

    if not text or not entities:
        return []

    result = []

    for entity in entities:

        if entity.type != "custom_emoji":
            continue

        custom_id = entity.custom_emoji_id

        if not custom_id:
            continue

        # Telegram entity offset UTF-16 based.
        # Python slicing-এর জন্য সহজভাবে entity-এর
        # কাছাকাছি emoji বের করার চেষ্টা করছি।
        emoji = "🔹"

        try:
            # বেশিরভাগ ক্ষেত্রে entity length ছোট এবং
            # text-এর corresponding character পাওয়া যায়।
            emoji = text[entity.offset:entity.offset + entity.length]

            if not emoji:
                emoji = "🔹"

        except Exception:
            emoji = "🔹"

        result.append({
            "id": str(custom_id),
            "emoji": emoji,
            "offset": entity.offset,
            "length": entity.length
        })

    return result



# =========================================================
# UNIQUE EMOJIS
# =========================================================

def unique_emojis(
    items: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:

    seen = set()
    result = []

    for item in items:

        emoji_id = item["id"]

        if emoji_id in seen:
            continue

        seen.add(emoji_id)
        result.append(item)

    return result



# =========================================================
# FORMAT EMOJI RESULT
# =========================================================

def format_emoji_results(
    items: List[Dict[str, Any]],
    title: str = "🎯 <b>Premium Emoji IDs</b>"
) -> str:

    if not items:
        return (
            "❌ <b>No Premium/Custom Emoji Found.</b>\n\n"
            "Send me a Telegram Premium Custom Emoji "
            "or a message containing one."
        )

    items = unique_emojis(items)

    lines = [
        title,
        "",
        f"📊 <b>Total:</b> {len(items)}",
        ""
    ]

    for index, item in enumerate(items, start=1):

        emoji = escape(item["emoji"])
        emoji_id = escape(item["id"])

        # custom emoji preserve করার জন্য
        # Telegram HTML tg-emoji ব্যবহার করছি।
        emoji_display = (
            f'<tg-emoji emoji-id="{emoji_id}">'
            f'{emoji}'
            f'</tg-emoji>'
        )

        lines.append(
            f"{index}. {emoji_display} "
            f"<code>{emoji_id}</code>"
        )

    return "\n".join(lines)



# =========================================================
# PACK HANDLER
# =========================================================

async def process_pack(
    message: Message,
    pack_name: str
):

    try:

        sticker_set = await message.bot.get_sticker_set(
            name=pack_name
        )

    except Exception as e:

        await message.answer(
            "❌ <b>Emoji Pack পাওয়া যায়নি.</b>\n\n"
            f"<code>{escape(str(e))}</code>",
            parse_mode="HTML"
        )

        return

    if not sticker_set:
        await message.answer(
            "❌ Emoji Pack পাওয়া যায়নি.",
            parse_mode="HTML"
        )
        return

    stickers = sticker_set.stickers

    results = []

    for sticker in stickers:

        # শুধু custom emoji
        if sticker.type != "custom_emoji":
            continue

        emoji_id = sticker.custom_emoji_id

        if not emoji_id:
            continue

        emoji = sticker.emoji or "🔹"

        results.append({
            "id": str(emoji_id),
            "emoji": emoji
        })

    if not results:

        await message.answer(
            "❌ এই pack-এ কোনো Custom Emoji পাওয়া যায়নি.",
            parse_mode="HTML"
        )

        return

    title = (
        "📦 <b>Premium Emoji Pack</b>\n\n"
        f"🏷 <b>Name:</b> "
        f"<code>{escape(sticker_set.name)}</code>\n"
        f"📝 <b>Title:</b> "
        f"{escape(sticker_set.title)}\n\n"
        "🎯 <b>Emoji IDs</b>"
    )

    body = format_emoji_results(
        results,
        title=title
    )

    await send_long_message(
        message,
        body
    )



# =========================================================
# START
# =========================================================

@router.message(CommandStart())
async def start_handler(message: Message):

    text = (
        "👋 <b>Welcome to Premium Emoji ID Extractor!</b>\n\n"

        "আমি Telegram Premium/Custom Emoji-এর "
        "ID বের করতে পারি। 🚀\n\n"

        "✨ <b>যা করতে পারি:</b>\n\n"

        "• Premium Emoji পাঠান → ID পাবেন\n"
        "• অনেক Emoji পাঠান → সব ID পাবেন\n"
        "• Emoji Pack Link পাঠান → পুরো Pack-এর ID পাবেন\n"
        "• Text পাঠান → Text-এর Custom Emoji খুঁজে বের করব\n"
        "• Caption পাঠান → Caption-এর Emoji ID বের করব\n"
        "• Forwarded Message → Custom Emoji Scan করব\n\n"

        "📌 <b>Example:</b>\n"
        "<code>https://t.me/addemoji/PackName</code>"
    )

    await message.answer(
        text,
        parse_mode="HTML"
    )



# =========================================================
# HELP
# =========================================================

@router.message(Command("help"))
async def help_handler(message: Message):

    text = (
        "🛠 <b>How To Use</b>\n\n"

        "1️⃣ একটি Premium/Custom Emoji পাঠান।\n"
        "→ আমি Emoji ID দেখাব।\n\n"

        "2️⃣ Custom Emoji থাকা কোনো Text পাঠান।\n"
        "→ Text-এর সব Custom Emoji detect করব।\n\n"

        "3️⃣ Emoji Pack Link পাঠান।\n"
        "→ Pack-এর সব Custom Emoji + ID দেখাব।\n\n"

        "4️⃣ Caption সহ কোনো Media পাঠান।\n"
        "→ Caption-এর Custom Emoji detect করব।\n\n"

        "5️⃣ কোনো Message Forward করুন।\n"
        "→ Message-এর Custom Emoji scan করব।"
    )

    await message.answer(
        text,
        parse_mode="HTML"
    )



# =========================================================
# TEXT / PACK LINK HANDLER
# =========================================================

@router.message(F.text)
async def text_handler(message: Message):

    text = message.text or ""

    # -----------------------------------------------------
    # First check Pack Link
    # -----------------------------------------------------

    match = PACK_REGEX.search(text)

    if match:

        pack_name = match.group(1)

        await process_pack(
            message,
            pack_name
        )

        return

    # -----------------------------------------------------
    # Otherwise scan custom emojis
    # -----------------------------------------------------

    emojis = extract_custom_emojis(
        message.text or "",
        message.entities
    )

    if emojis:

        result = format_emoji_results(
            emojis,
            title="🔍 <b>Premium Emojis Found</b>"
        )

        await send_long_message(
            message,
            result
        )

        return

    await message.answer(
        "🤔 <b>কোনো Premium/Custom Emoji পাওয়া যায়নি.</b>\n\n"
        "একটি Premium Emoji, Text অথবা Emoji Pack Link পাঠান।",
        parse_mode="HTML"
    )



# =========================================================
# MEDIA / CAPTION HANDLER
# =========================================================

@router.message(
    F.photo |
    F.video |
    F.animation |
    F.document |
    F.audio |
    F.voice |
    F.video_note
)
async def media_handler(message: Message):

    caption = message.caption or ""
    entities = message.caption_entities

    emojis = extract_custom_emojis(
        caption,
        entities
    )

    if not emojis:

        await message.answer(
            "📭 এই Caption-এ কোনো Premium/Custom Emoji পাওয়া যায়নি।"
        )

        return

    result = format_emoji_results(
        emojis,
        title="🔍 <b>Caption Premium Emojis</b>"
    )

    await send_long_message(
        message,
        result
    )



# =========================================================
# FORWARDED MESSAGE HANDLER
# =========================================================

@router.message(F.forward_origin)
async def forwarded_handler(message: Message):

    text = message.text or message.caption or ""

    entities = (
        message.entities
        if message.text
        else message.caption_entities
    )

    emojis = extract_custom_emojis(
        text,
        entities
    )

    if not emojis:

        await message.answer(
            "📭 Forwarded message-এ কোনো "
            "Premium/Custom Emoji পাওয়া যায়নি।"
        )

        return

    result = format_emoji_results(
        emojis,
        title="🔎 <b>Forwarded Message Emojis</b>"
    )

    await send_long_message(
        message,
        result
    )



# =========================================================
# MAIN
# =========================================================

async def main():

    bot = Bot(
        token=BOT_TOKEN
    )

    dp = Dispatcher()

    dp.include_router(router)

    print("====================================")
    print(" Premium Emoji ID Bot")
    print(" Bot is starting...")
    print("====================================")

    await dp.start_polling(
        bot
    )


if __name__ == "__main__":

    # Flask আলাদা thread-এ
    flask_thread = threading.Thread(
        target=run_flask,
        daemon=True
    )

    flask_thread.start()

    # Telegram bot
    asyncio.run(main())
