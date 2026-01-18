from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pymongo import MongoClient
import os, time, asyncio

# -------- CONFIG --------
API_ID = int(os.getenv("API_ID"))
API_HASH = os.getenv("API_HASH")
BOT_TOKEN = os.getenv("BOT_TOKEN")

OWNER_ID = int(os.getenv("OWNER_ID"))
ADMIN_IDS = list(map(int, os.getenv("ADMIN_IDS").split(",")))

CHANNEL_ID = int(os.getenv("CHANNEL_ID"))
DELETE_AFTER = int(os.getenv("DELETE_AFTER"))

MONGO_URL = os.getenv("MONGO_URL")

# -------- INIT --------
mongo = MongoClient(MONGO_URL)
db = mongo["filebot"]
files = db["files"]
users = db["users"]

upload_buffer = {}

app = Client("storagebot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

# -------- UTILS --------
def is_admin(uid):
    return uid == OWNER_ID or uid in ADMIN_IDS

async def is_subscribed(client, uid):
    try:
        await client.get_chat_member(CHANNEL_ID, uid)
        return True
    except:
        return False

def add_user(uid):
    users.update_one({"user_id": uid}, {"$set": {"user_id": uid}}, upsert=True)

# -------- FILE BUFFER --------
@app.on_message(filters.private & filters.document)
async def buffer_files(client, msg):
    if not is_admin(msg.from_user.id):
        return

    uid = msg.from_user.id
    upload_buffer.setdefault(uid, []).append(msg.document.file_id)

    await msg.reply(
        f"📥 Added to folder\nCurrent files: {len(upload_buffer[uid])}\n\n"
        "Send /done when finished"
    )

# -------- FINALIZE FOLDER --------
@app.on_message(filters.command("done"))
async def save_folder(client, msg):
    uid = msg.from_user.id
    if uid not in upload_buffer:
        return await msg.reply("❌ No files buffered")

    key = f"FOLDER_{int(time.time())}"

    files.insert_one({
        "key": key,
        "files": upload_buffer[uid],
        "downloads": 0,
        "time": time.time()
    })

    del upload_buffer[uid]

    link = f"https://t.me/{(await client.get_me()).username}?start={key}"
    await msg.reply(f"✅ Folder saved\n\n🔗 {link}")

# -------- START / ACCESS --------
@app.on_message(filters.command("start"))
async def start(client, msg):
    uid = msg.from_user.id
    add_user(uid)

    if not await is_subscribed(client, uid):
        return await msg.reply(
            "❗ Channel join kar pehle",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Join", url="https://t.me/YOUR_CHANNEL")]
            ])
        )

    if len(msg.command) == 1:
        return await msg.reply("👋 Welcome to File Storage Bot")

    key = msg.command[1]
    data = files.find_one({"key": key})
    if not data:
        return await msg.reply("❌ Link expired")

    files.update_one({"key": key}, {"$inc": {"downloads": 1}})

    sent = []
    for f in data["files"]:
        s = await client.send_document(uid, f)
        sent.append(s)

    await asyncio.sleep(DELETE_AFTER)
    for s in sent:
        await s.delete()

# -------- STATS --------
@app.on_message(filters.command("stats"))
async def stats(client, msg):
    if not is_admin(msg.from_user.id):
        return

    total_users = users.count_documents({})
    total_files = files.count_documents({})
    total_downloads = sum(x["downloads"] for x in files.find())

    await msg.reply(
        f"📊 **Bot Stats**\n\n"
        f"👥 Users: {total_users}\n"
        f"📂 Folders: {total_files}\n"
        f"⬇️ Downloads: {total_downloads}"
    )

# -------- BROADCAST --------
@app.on_message(filters.command("broadcast"))
async def broadcast(client, msg):
    if not is_admin(msg.from_user.id):
        return

    if not msg.reply_to_message:
        return await msg.reply("❌ Reply to a message")

    sent = 0
    for u in users.find():
        try:
            await msg.reply_to_message.copy(u["user_id"])
            sent += 1
        except:
            pass

    await msg.reply(f"✅ Broadcast sent to {sent} users")

# -------- AUTO CLEAN --------
async def cleaner():
    while True:
        now = time.time()
        files.delete_many({"time": {"$lt": now - DELETE_AFTER}})
        await asyncio.sleep(600)

app.start()
app.loop.create_task(cleaner())
app.idle()
