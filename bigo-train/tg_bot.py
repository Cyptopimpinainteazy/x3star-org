import asyncio
import json
import os

import redis.asyncio as redis
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command

BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
r = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"), decode_responses=True)

bot = Bot(token=BOT_TOKEN or "placeholder_token")
dp = Dispatcher()


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "X3·STAR Telemetry Bot.\n"
        "Link your creator ID to receive queue, raid, and affiliate alerts:\n"
        "/link YOUR_ID"
    )


@dp.message(Command("link"))
async def cmd_link(message: types.Message):
    parts = (message.text or "").split()
    if len(parts) < 2:
        return await message.answer("Usage: /link your_creator_id")
    bigo_id = parts[1].strip()
    raw = await r.get(f"user:bigo:{bigo_id}")
    if not raw:
        return await message.answer("Board the train on the site first, then link your ID here.")
    user = json.loads(raw)
    user["tg_chat_id"] = message.chat.id
    await r.set(f"user:bigo:{bigo_id}", json.dumps(user))
    await message.answer(f"Linked to {user['nickname']} ({bigo_id}).")


async def notification_dispatcher():
    while True:
        try:
            item = await r.blpop("tg:notifications", timeout=5)
            if item:
                _, data_str = item
                data = json.loads(data_str)
                await bot.send_message(chat_id=data["chat_id"], text=data["text"])
        except Exception as e:
            print(f"TG dispatch error: {e}")
            await asyncio.sleep(2)


async def main():
    if not BOT_TOKEN or BOT_TOKEN == "placeholder_token":
        print("TG_BOT_TOKEN not configured; standing by.")
        while True:
            await asyncio.sleep(3600)
    asyncio.create_task(notification_dispatcher())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
