import sqlite3


class SettingsStore:
    def __init__(self, database_path):
        self.connection = sqlite3.connect(database_path)
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS groups (chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS disabled_groups (chat_id INTEGER PRIMARY KEY)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS group_settings "
            "(chat_id INTEGER PRIMARY KEY, delete_delay INTEGER NOT NULL)"
        )
        self.connection.commit()

    def get_delete_delay(self, default):
        row = self.connection.execute(
            "SELECT value FROM settings WHERE name = 'delete_delay'"
        ).fetchone()
        if row is None:
            self.set_delete_delay(default)
            return default
        return int(row[0])

    def set_delete_delay(self, seconds):
        with self.connection:
            self.connection.execute(
                "INSERT INTO settings (name, value) VALUES ('delete_delay', ?) "
                "ON CONFLICT(name) DO UPDATE SET value = excluded.value",
                (str(seconds),),
            )

    def get_group_delete_delay(self, chat_id, default):
        row = self.connection.execute(
            "SELECT delete_delay FROM group_settings WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()
        return int(row[0]) if row else default

    def set_group_delete_delay(self, chat_id, seconds):
        with self.connection:
            self.connection.execute(
                "INSERT INTO group_settings (chat_id, delete_delay) VALUES (?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET delete_delay = excluded.delete_delay",
                (chat_id, seconds),
            )

    def get_group_title(self, chat_id):
        row = self.connection.execute(
            "SELECT title FROM groups WHERE chat_id = ?", (chat_id,)
        ).fetchone()
        return row[0] if row else None

    def add_group(self, chat_id, title):
        with self.connection:
            self.connection.execute(
                "INSERT INTO groups (chat_id, title) VALUES (?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET title = excluded.title",
                (chat_id, title),
            )
            self.connection.execute(
                "DELETE FROM disabled_groups WHERE chat_id = ?", (chat_id,)
            )

    def remove_group(self, chat_id, env_chat_ids):
        with self.connection:
            self.connection.execute("DELETE FROM groups WHERE chat_id = ?", (chat_id,))
            self.connection.execute(
                "DELETE FROM group_settings WHERE chat_id = ?", (chat_id,)
            )
            if chat_id in env_chat_ids:
                self.connection.execute(
                    "INSERT OR IGNORE INTO disabled_groups (chat_id) VALUES (?)",
                    (chat_id,),
                )
            else:
                self.connection.execute(
                    "DELETE FROM disabled_groups WHERE chat_id = ?", (chat_id,)
                )

    def get_monitored_group_ids(self, env_chat_ids):
        disabled = {
            row[0]
            for row in self.connection.execute("SELECT chat_id FROM disabled_groups")
        }
        added = {
            row[0] for row in self.connection.execute("SELECT chat_id FROM groups")
        }
        return (set(env_chat_ids) - disabled) | added

    def close(self):
        self.connection.close()
