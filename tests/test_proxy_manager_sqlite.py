import os
import tempfile
import unittest

from src.utils.proxy_manager import ProxyManager


class ProxyManagerSQLiteTest(unittest.TestCase):
    def test_connection_uses_five_second_busy_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "proxy.db")
            manager = ProxyManager(database, "")
            with manager.connection() as db:
                timeout = db.execute("PRAGMA busy_timeout").fetchone()[0]
            self.assertEqual(timeout, 5000)


if __name__ == "__main__":
    unittest.main()
