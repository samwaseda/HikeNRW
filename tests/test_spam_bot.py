import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import telebot

from HikeNRW.spam_bot import has_telegram_link, main, moderate_message


def message(text="", caption="", entities=None, caption_entities=None, **kwargs):
    return SimpleNamespace(
        text=text,
        caption=caption,
        entities=entities,
        caption_entities=caption_entities,
        chat=SimpleNamespace(type="supergroup", id=-100, title="Hikers"),
        from_user=SimpleNamespace(id=42),
        sender_chat=None,
        message_id=10,
        **kwargs,
    )


def admin(user_id, is_bot=False):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, is_bot=is_bot))


class SpamBotTests(unittest.TestCase):
    def setUp(self):
        self.bot = Mock()
        self.bot.get_chat_administrators.return_value = [admin(1), admin(2)]

    def test_detects_links_in_text_captions_and_hidden_links(self):
        for msg in (
            message(text="Join HTTPS://T.ME/group"),
            message(caption="telegram.me/group"),
            message(text="tg://resolve?domain=group"),
            message(entities=[SimpleNamespace(type="text_link", url="https://t.me/x")]),
            message(
                caption_entities=[
                    SimpleNamespace(type="text_link", url="https://telegram.dog/x")
                ]
            ),
        ):
            with self.subTest(msg=msg):
                self.assertTrue(has_telegram_link(msg))

    def test_does_not_match_unrelated_domains_or_email(self):
        for text in (
            "https://t.me.example.com",
            "https://t.me@evil.com",
            "user@t.me",
            "nottelegram.me",
        ):
            with self.subTest(text=text):
                self.assertFalse(has_telegram_link(message(text=text)))

    def test_deletes_bans_and_notifies_admins(self):
        moderate_message(self.bot, message(text="t.me/spam"))
        self.bot.delete_message.assert_called_once_with(-100, 10)
        self.bot.ban_chat_member.assert_called_once_with(-100, 42)
        self.assertEqual(
            [c.args[0] for c in self.bot.send_message.call_args_list], [1, 2]
        )
        self.assertIn(
            "Message deleted. User banned.", self.bot.send_message.call_args.args[1]
        )

    def test_admins_and_unrelated_messages_are_ignored(self):
        msg = message(text="t.me/legitimate")
        msg.from_user.id = 1
        moderate_message(self.bot, msg)
        moderate_message(self.bot, message(text="Hello"))
        self.bot.delete_message.assert_not_called()
        self.bot.ban_chat_member.assert_not_called()

    def test_reports_partial_failure_and_falls_back_to_group(self):
        self.bot.delete_message.side_effect = RuntimeError("no permission")
        self.bot.send_message.side_effect = [
            RuntimeError("not started"),
            RuntimeError("not started"),
            None,
        ]
        moderate_message(self.bot, message(text="t.me/spam"))
        self.bot.ban_chat_member.assert_called_once_with(-100, 42)
        self.assertEqual(self.bot.send_message.call_args.args[0], -100)
        self.assertIn(
            "Failed to delete message. User banned.",
            self.bot.send_message.call_args.args[1],
        )

    def test_admin_lookup_failure_does_not_punish_sender(self):
        self.bot.get_chat_administrators.side_effect = RuntimeError("unavailable")
        moderate_message(self.bot, message(text="t.me/spam"))
        self.bot.delete_message.assert_not_called()
        self.bot.ban_chat_member.assert_not_called()
        self.assertIn("message left untouched", self.bot.send_message.call_args.args[1])

    def test_registers_handlers_for_new_and_edited_messages(self):
        bot = telebot.TeleBot("123456:example", threaded=False)
        bot.infinity_polling = Mock()
        bot.get_chat_administrators = Mock(return_value=[admin(1)])
        bot.delete_message = Mock()
        bot.ban_chat_member = Mock()
        bot.send_message = Mock()
        with (
            patch("HikeNRW.spam_bot.Path.read_text", return_value="123456:example"),
            patch("HikeNRW.spam_bot.telebot.TeleBot", return_value=bot),
        ):
            main()

        payload = {
            "message_id": 10,
            "date": 0,
            "chat": {"id": -100, "type": "supergroup", "title": "Hikers"},
            "from": {"id": 42, "is_bot": False, "first_name": "User"},
            "text": "t.me/spam",
        }
        bot.process_new_updates(
            [
                telebot.types.Update.de_json({"update_id": 1, "message": payload}),
                telebot.types.Update.de_json(
                    {"update_id": 2, "edited_message": payload}
                ),
            ]
        )
        self.assertEqual(bot.delete_message.call_count, 2)
        self.assertEqual(bot.ban_chat_member.call_count, 2)


if __name__ == "__main__":
    unittest.main()
