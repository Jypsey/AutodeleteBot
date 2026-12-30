# AutoDeleterUBot

## Contact
Developed by @xditya.
- [GitHub](https://github.com/xditya)
- [Telegram](https://xditya.t.me)
- [Website](https://xditya.me)

**Redistibution is strictly prohibited.**

# Variables
- `API_ID` and `API_HASH` -> get them from [my.telegram.org/apps](my.telegram.org/apps)
- `SESSION` -> a telethon session string. Get it from [here](https://replit.com/@TeamUltroid/UltroidStringSession)
- `BOT_TOKEN` -> token for the separate admin bot created with [@BotFather](https://t.me/BotFather)
- `ADMIN_IDS` -> space-separated numeric Telegram user IDs allowed to use the admin bot
- `DELETE_IN` -> initial delay before deleting new messages; use `0s` for immediate deletion, or values such as `1h`, `1m`, and `1s`
- `WORK_CHAT_IDS` -> space- or comma-separated IDs of chats the user account should monitor

The admin bot provides Settings for adding groups, listing/removing connected groups,
setting the default deletion delay, and requesting deletion of all available
messages in a group. Adding a group prompts for its own deletion delay; the group
settings also let admins change that delay later. Groups from `WORK_CHAT_IDS` use
the default delay until a per-group delay is set. Bulk deletion requires a
confirmation and depends on the user account's permissions in that group. Runtime
group changes and delays are saved in `autodelete.sqlite3`; groups removed from
`WORK_CHAT_IDS` stay disabled until added again through the admin bot.

# Deploy
Add the repository and all required variables to your hosting service.

# Locals/VPS
- Clone the repository using `git clone https://github.com/xditya/AutoDeleterUBot`
- Navigate into the folder `cd AutoDeleterUBot`
- Copy `.env.sample` to `.env` and fill in your credentials and IDs.
- Run the bot `python bot.py`

# Doubts/Support
Contact me: [@xditya](#contacts)


(c) [@Bots4Sale](https://t.me/Bots4Sale)