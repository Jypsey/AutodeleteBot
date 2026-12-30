import asyncio
import logging
from pathlib import Path

from decouple import config
from telethon import Button, TelegramClient, events, types, utils
from telethon.sessions import StringSession

from helpers import time_formatter
from settings_store import SettingsStore

logging.basicConfig(
    level=logging.INFO, format="[%(levelname)s] %(asctime)s - %(message)s"
)
log = logging.getLogger("AutoDeleter")


class BulkDeleteError(Exception):
    def __init__(self, deleted_count, cause):
        self.deleted_count = deleted_count
        super().__init__(str(cause))


def parse_ids(value):
    return [int(part) for part in value.replace(",", " ").split()]


API_ID = config("API_ID", cast=int)
API_HASH = config("API_HASH")
SESSION = config("SESSION")
BOT_TOKEN = config("BOT_TOKEN")
ADMIN_IDS = set(parse_ids(config("ADMIN_IDS")))
DELETE_IN = config("DELETE_IN", default="0s")
WORK_CHAT_IDS = parse_ids(config("WORK_CHAT_IDS", default=""))

DEFAULT_DELETE_DELAY = time_formatter(DELETE_IN)
if DEFAULT_DELETE_DELAY is None:
    raise ValueError("DELETE_IN must be a non-negative duration such as 0s, 5m, or 1h")
if not ADMIN_IDS:
    raise ValueError("ADMIN_IDS must contain at least one Telegram user ID")


class AdminController:
    def __init__(self, user_client, bot_client, store, env_chat_ids):
        self.user_client = user_client
        self.bot_client = bot_client
        self.store = store
        self.env_chat_ids = set(env_chat_ids)
        self.pending_inputs = {}
        self.delete_delay = store.get_delete_delay(DEFAULT_DELETE_DELAY)

    def register_handlers(self):
        self.user_client.add_event_handler(
            self.on_user_private_message,
            events.NewMessage(incoming=True, func=lambda event: event.is_private),
        )
        self.bot_client.add_event_handler(
            self.on_admin_message,
            events.NewMessage(incoming=True, func=lambda event: event.is_private),
        )
        self.bot_client.add_event_handler(self.on_callback, events.CallbackQuery)
        self.user_client.add_event_handler(
            self.on_group_message,
            events.NewMessage(
                func=lambda event: event.chat_id in self.monitored_chat_ids()
            ),
        )

    def monitored_chat_ids(self):
        return self.store.get_monitored_group_ids(self.env_chat_ids)

    @staticmethod
    def welcome_buttons():
        return [[Button.inline("Settings", b"main:settings")]]

    @staticmethod
    def settings_buttons():
        return [
            [
                Button.inline("Add groups", b"group:add"),
                Button.inline("Connected groups", b"group:list"),
            ],
            [Button.inline("Time", b"time:menu")],
            [Button.inline("Back", b"main:welcome")],
        ]

    async def connected_group_buttons(self):
        buttons = [[Button.inline("Add group", b"group:add")]]
        for chat_id in sorted(self.monitored_chat_ids()):
            title = self.store.get_group_title(chat_id)
            try:
                entity = await self.user_client.get_entity(chat_id)
                title = getattr(entity, "title", None) or title
            except Exception:
                log.warning("Could not resolve connected chat %s", chat_id, exc_info=True)
            label = title or str(chat_id)
            buttons.append(
                [Button.inline(f"{label[:40]} ({chat_id})", f"group:show:{chat_id}".encode())]
            )
        buttons.append([Button.inline("Back", b"main:settings")])
        return buttons

    @staticmethod
    def time_buttons():
        return [
            [
                Button.inline("Set time", b"time:set"),
                Button.inline("Current time", b"time:current"),
            ],
            [Button.inline("Back", b"main:settings")],
        ]

    @staticmethod
    def group_buttons(chat_id):
        return [
            [
                Button.inline("Remove group", f"group:remove:{chat_id}".encode()),
                Button.inline("Change time", f"group:time:{chat_id}".encode()),
            ],
            [
                Button.inline(
                    "Delete all messages", f"group:delete:{chat_id}".encode()
                ),
            ],
            [Button.inline("Back", b"group:list")],
        ]

    async def on_admin_message(self, event):
        if event.sender_id not in ADMIN_IDS:
            return

        text = (event.raw_text or "").strip()
        command = (
            text.split(maxsplit=1)[0].split("@", maxsplit=1)[0] if text else ""
        )
        if command == "/start":
            self.pending_inputs.pop(event.sender_id, None)
            first_name = (
                getattr(await event.get_sender(), "first_name", None) or "admin"
            )
            await event.respond(
                f"Welcome, {first_name}! Use Settings to manage monitored "
                "groups and deletion time.",
                buttons=self.welcome_buttons(),
            )
            return

        if text == "/cancel":
            self.pending_inputs.pop(event.sender_id, None)
            await event.respond("Cancelled.", buttons=self.welcome_buttons())
            return

        pending_action = self.pending_inputs.pop(event.sender_id, None)
        if pending_action == "add_group_id":
            await self.add_group_from_message(event, text)
        elif pending_action == "set_global_time":
            await self.set_time_from_message(event, text)
        elif isinstance(pending_action, tuple):
            action = pending_action[0]
            if action == "add_group_delay":
                await self.finish_adding_group(
                    event, text, pending_action[1], pending_action[2]
                )
            elif action == "set_group_delay":
                await self.set_group_delay_from_message(
                    event, text, pending_action[1]
                )

    async def add_group_from_message(self, event, text):
        try:
            requested_id = int(text)
            entity = await self.user_client.get_entity(requested_id)
            is_group = isinstance(entity, types.Chat) or (
                isinstance(entity, types.Channel)
                and (
                    getattr(entity, "megagroup", False)
                    or getattr(entity, "gigagroup", False)
                )
            )
            if not is_group:
                raise ValueError("That ID does not resolve to a group.")
            chat_id = utils.get_peer_id(entity)
            title = getattr(entity, "title", str(chat_id))
            await event.respond(
                f"Send the deletion delay for {title} ({chat_id}), such as "
                "0s, 5m, or 1h. Send /cancel to stop."
            )
            self.pending_inputs[event.sender_id] = (
                "add_group_delay",
                chat_id,
                title,
            )
        except (TypeError, ValueError) as exc:
            await event.respond(
                f"Could not add that group: {exc}\nSend a valid group ID or /cancel."
            )
        except Exception as exc:
            log.exception("Unable to resolve requested group ID")
            await event.respond(
                f"Could not access that group: {exc}\nMake sure the user account has joined it."
            )

    async def finish_adding_group(self, event, text, chat_id, title):
        delay = time_formatter(text)
        if delay is None:
            self.pending_inputs[event.sender_id] = (
                "add_group_delay",
                chat_id,
                title,
            )
            await event.respond(
                "Invalid time. Send a non-negative duration such as 0s, 5m, "
                "or 1h, or /cancel."
            )
            return

        self.store.add_group(chat_id, title)
        self.store.set_group_delete_delay(chat_id, delay)
        await event.respond(
            f"Added {title} ({chat_id}). New messages will be deleted after "
            f"{self.format_duration(delay)}.",
            buttons=self.settings_buttons(),
        )

    async def set_group_delay_from_message(self, event, text, chat_id):
        delay = time_formatter(text)
        if delay is None:
            self.pending_inputs[event.sender_id] = ("set_group_delay", chat_id)
            await event.respond(
                "Invalid time. Send a non-negative duration such as 0s, 5m, "
                "or 1h, or /cancel."
            )
            return

        self.store.set_group_delete_delay(chat_id, delay)
        title = await self.group_title(chat_id)
        await event.respond(
            f"{title} will now delete new messages after "
            f"{self.format_duration(delay)}.",
            buttons=await self.connected_group_buttons(),
        )

    async def set_time_from_message(self, event, text):
        delay = time_formatter(text)
        if delay is None:
            await event.respond(
                "Invalid time. Send a non-negative duration such as 0s, 5m, or 1h, or /cancel."
            )
            self.pending_inputs[event.sender_id] = "set_global_time"
            return

        self.store.set_delete_delay(delay)
        self.delete_delay = delay
        await event.respond(
            f"New messages will be deleted after {self.format_duration(delay)}.",
            buttons=self.time_buttons(),
        )

    async def on_group_message(self, event):
        delay = self.store.get_group_delete_delay(
            event.chat_id, self.delete_delay
        )
        if delay:
            await asyncio.sleep(delay)
        try:
            await event.delete()
        except Exception:
            log.exception(
                "Unable to delete message from sender %s in chat %s",
                event.sender_id,
                event.chat_id,
            )

    async def on_user_private_message(self, event):
        await event.reply("Hi")

    async def on_callback(self, event):
        if event.sender_id not in ADMIN_IDS:
            return

        data = event.data.decode("utf-8")
        if data == "main:welcome":
            self.pending_inputs.pop(event.sender_id, None)
            await event.edit(
                "Welcome! Use Settings to manage the userbot.",
                buttons=self.welcome_buttons(),
            )
        elif data == "main:settings":
            self.pending_inputs.pop(event.sender_id, None)
            await event.edit("Settings", buttons=self.settings_buttons())
        elif data == "group:add":
            self.pending_inputs[event.sender_id] = "add_group_id"
            await event.edit(
                "Send the numeric group ID. The user account must already be "
                "a member. Send /cancel to stop.",
                buttons=[[Button.inline("Cancel", b"main:settings")]],
            )
        elif data == "group:list":
            await event.edit(
                "Connected groups (select one to manage it):",
                buttons=await self.connected_group_buttons(),
            )
        elif data.startswith("group:show:"):
            chat_id = int(data.rsplit(":", 1)[1])
            if chat_id not in self.monitored_chat_ids():
                await event.answer("That group is no longer connected.", alert=True)
                return
            title = await self.group_title(chat_id)
            delay = self.store.get_group_delete_delay(chat_id, self.delete_delay)
            await event.edit(
                f"{title} ({chat_id})\n"
                f"New-message deletion delay: {self.format_duration(delay)}",
                buttons=self.group_buttons(chat_id),
            )
        elif data.startswith("group:remove:"):
            chat_id = int(data.rsplit(":", 1)[1])
            if chat_id not in self.monitored_chat_ids():
                await event.answer("That group is no longer connected.", alert=True)
                return
            self.store.remove_group(chat_id, self.env_chat_ids)
            await event.edit(
                "Group removed from monitoring.",
                buttons=await self.connected_group_buttons(),
            )
        elif data.startswith("group:delete:"):
            chat_id = int(data.rsplit(":", 1)[1])
            if chat_id not in self.monitored_chat_ids():
                await event.answer("That group is no longer connected.", alert=True)
                return
            title = await self.group_title(chat_id)
            await event.edit(
                f"Delete every message currently available in {title} "
                f"({chat_id})? This cannot be undone.",
                buttons=[
                    [
                        Button.inline(
                            "Confirm delete all",
                            f"group:confirm:{chat_id}".encode(),
                        ),
                        Button.inline("Cancel", f"group:show:{chat_id}".encode()),
                    ]
                ],
            )
        elif data.startswith("group:confirm:"):
            chat_id = int(data.rsplit(":", 1)[1])
            if chat_id not in self.monitored_chat_ids():
                await event.answer("That group is no longer connected.", alert=True)
                return
            await event.answer("Deleting messages. This may take some time.")
            await event.edit("Deleting messages…")
            try:
                count = await self.delete_all_messages(chat_id)
                await event.edit(
                    f"Deleted {count} messages.",
                    buttons=[[Button.inline("Back to groups", b"group:list")]],
                )
            except Exception as exc:
                log.exception("Bulk deletion failed for chat %s", chat_id)
                await event.edit(
                    f"Deletion stopped after {getattr(exc, 'deleted_count', 0)} messages: {exc}",
                    buttons=[[Button.inline("Back to groups", b"group:list")]],
                )
        elif data == "time:menu":
            await event.edit("Deletion time", buttons=self.time_buttons())
        elif data == "time:current":
            await event.answer(
                f"Current deletion delay: {self.format_duration(self.delete_delay)}",
                alert=True,
            )
        elif data == "time:set":
            self.pending_inputs[event.sender_id] = "set_global_time"
            await event.edit(
                "Send the deletion delay for new messages (for example "
                "0s, 5m, or 1h). Send /cancel to stop.",
                buttons=[[Button.inline("Cancel", b"main:settings")]],
            )
        elif data.startswith("group:time:"):
            chat_id = int(data.rsplit(":", 1)[1])
            if chat_id not in self.monitored_chat_ids():
                await event.answer("That group is no longer connected.", alert=True)
                return
            self.pending_inputs[event.sender_id] = ("set_group_delay", chat_id)
            await event.edit(
                "Send the new deletion delay for this group, such as "
                "0s, 5m, or 1h. Send /cancel to stop."
            )

    async def group_title(self, chat_id):
        try:
            entity = await self.user_client.get_entity(chat_id)
            return getattr(entity, "title", None) or str(chat_id)
        except Exception:
            log.warning("Could not resolve title for chat %s", chat_id, exc_info=True)
            return self.store.get_group_title(chat_id) or str(chat_id)

    async def delete_all_messages(self, chat_id):
        entity = await self.user_client.get_entity(chat_id)
        deleted = 0
        batch = []
        try:
            async for message in self.user_client.iter_messages(
                entity, limit=None
            ):
                batch.append(message.id)
                if len(batch) == 100:
                    await self.user_client.delete_messages(entity, batch, revoke=True)
                    deleted += len(batch)
                    batch.clear()
            if batch:
                await self.user_client.delete_messages(entity, batch, revoke=True)
                deleted += len(batch)
        except Exception as exc:
            raise BulkDeleteError(deleted, exc) from exc
        return deleted

    @staticmethod
    def format_duration(seconds):
        if seconds == 0:
            return "0 seconds (immediate)"
        parts = []
        for unit_seconds, suffix in ((3600, "h"), (60, "m"), (1, "s")):
            value, seconds = divmod(seconds, unit_seconds)
            if value:
                parts.append(f"{value}{suffix}")
        return " ".join(parts)


async def resolve_env_chat_ids(client, configured_ids):
    resolved_ids = set()
    for chat_id in configured_ids:
        try:
            entity = await client.get_entity(chat_id)
            resolved_ids.add(utils.get_peer_id(entity))
        except Exception:
            log.warning(
                "Could not resolve WORK_CHAT_IDS entry %s; retaining its configured ID",
                chat_id,
                exc_info=True,
            )
            resolved_ids.add(chat_id)
    return resolved_ids


async def main():
    store = SettingsStore(Path(__file__).with_name("autodelete.sqlite3"))
    user_client = TelegramClient(StringSession(SESSION), API_ID, API_HASH)
    bot_client = TelegramClient("admin_bot", API_ID, API_HASH)
    try:
        log.info("Connecting user account.")
        await user_client.start()
        log.info("Connecting admin bot.")
        await bot_client.start(bot_token=BOT_TOKEN)

        env_chat_ids = await resolve_env_chat_ids(user_client, WORK_CHAT_IDS)
        controller = AdminController(user_client, bot_client, store, env_chat_ids)
        controller.register_handlers()

        user = await user_client.get_me()
        log.info(
            "User account %s is monitoring %d groups.",
            user.id,
            len(controller.monitored_chat_ids()),
        )
        log.info("Admin bot is ready for configured admins.")

        user_task = asyncio.create_task(user_client.run_until_disconnected())
        bot_task = asyncio.create_task(bot_client.run_until_disconnected())
        done, pending = await asyncio.wait(
            (user_task, bot_task), return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exception = task.exception()
            if exception:
                raise exception
        raise RuntimeError("A Telegram client disconnected; stopping both clients.")
    finally:
        await bot_client.disconnect()
        await user_client.disconnect()
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
