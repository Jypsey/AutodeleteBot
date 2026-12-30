import tempfile
import unittest
from pathlib import Path

from settings_store import SettingsStore


class SettingsStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SettingsStore(Path(self.temp_dir.name) / "settings.sqlite3")

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_runtime_groups_and_env_group_removal_persist(self):
        env_groups = {101, 202}
        self.store.add_group(303, "Runtime group")
        self.store.remove_group(101, env_groups)

        self.assertEqual(self.store.get_monitored_group_ids(env_groups), {202, 303})

        self.store.close()
        self.store = SettingsStore(Path(self.temp_dir.name) / "settings.sqlite3")
        self.assertEqual(self.store.get_monitored_group_ids(env_groups), {202, 303})

    def test_deletion_delay_persists_over_default(self):
        self.assertEqual(self.store.get_delete_delay(300), 300)
        self.store.set_delete_delay(0)
        self.assertEqual(self.store.get_delete_delay(60), 0)


if __name__ == "__main__":
    unittest.main()
