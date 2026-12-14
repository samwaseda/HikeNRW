import logging
import re
from pathlib import Path

import telebot

logger = logging.getLogger(__name__)
TELEGRAM_LINK = re.compile(
    r"(?<![\w@.-])(?:(?:https?://)?(?:www\.)?"
    r"(?:t\.me|telegram\.me|telegram\.dog)(?![\w.@-])|tg://)",
    re.IGNORECASE,
)
CONTENT_TYPES = ["text", "photo", "video", "animation", "document", "audio", "voice"]


def has_telegram_link(message):
    text = (message.text or "") + "\n" + (message.caption or "")
    entities = (message.entities or []) + (message.caption_entities or [])
    return bool(TELEGRAM_LINK.search(text)) or any(
        entity.type == "text_link" and entity.url and TELEGRAM_LINK.search(entity.url)
        for entity in entities
    )


def notify_admins(bot, message, admins, details):
    spam_message = message.text or message.caption or "[No text or caption]"
    notification = (
        f"Spam moderation in {message.chat.title} (chat ID: {message.chat.id}).\n"
        f"User ID: {message.from_user.id}\n"
        f"Message: {spam_message}\n{details}"
    )
    delivered = False
    for admin in admins:
        if admin.user.is_bot:
            continue
        try:
            bot.send_message(admin.user.id, notification)
            delivered = True
        except Exception:
            logger.exception("Could not notify admin %s", admin.user.id)
    if not delivered:
        try:
            bot.send_message(message.chat.id, notification)
        except Exception:
            logger.exception("Could not send moderation notice to group")


def moderate_message(bot, message):
    if (
        message.chat.type not in ("group", "supergroup")
        or not message.from_user
        or message.sender_chat
        or not has_telegram_link(message)
    ):
        return

    try:
        admins = bot.get_chat_administrators(message.chat.id)
    except Exception:
        logger.exception("Could not retrieve group admins; message left untouched")
        notify_admins(
            bot, message, [], "Could not check admins; message left untouched."
        )
        return

    if any(admin.user.id == message.from_user.id for admin in admins):
        return

    results = []
    try:
        bot.delete_message(message.chat.id, message.message_id)
        results.append("Message deleted.")
    except Exception:
        logger.exception("Could not delete message")
        results.append("Failed to delete message.")
    try:
        bot.ban_chat_member(message.chat.id, message.from_user.id)
        results.append("User banned.")
    except Exception:
        logger.exception("Could not ban user")
        results.append("Failed to ban user.")
    notify_admins(bot, message, admins, " ".join(results))


def main():
    token = (Path(__file__).parent / "BOT_API").read_text().splitlines()[0].strip()
    bot = telebot.TeleBot(token)

    @bot.message_handler(commands=["start"], chat_types=["private"])
    def start(message):
        bot.reply_to(message, "Ready to send spam moderation alerts.")

    @bot.message_handler(content_types=CONTENT_TYPES)
    @bot.edited_message_handler(content_types=CONTENT_TYPES)
    def check_message(message):
        moderate_message(bot, message)

    bot.infinity_polling(allowed_updates=["message", "edited_message"])


if __name__ == "__main__":
    main()
