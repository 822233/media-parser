import os
import tempfile
import unittest
import time
from contextlib import contextmanager
from unittest.mock import patch

from src.utils.proxy_manager import ProxyManager


class ProxyManagerSQLiteTest(unittest.TestCase):
    def test_connection_uses_five_second_busy_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "proxy.db")
            manager = ProxyManager(database, "")
            with manager.connection() as db:
                timeout = db.execute("PRAGMA busy_timeout").fetchone()[0]
            self.assertEqual(timeout, 5000)


    def test_replenish_does_not_take_write_lock_when_pool_is_full(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "proxy.db")
            manager = ProxyManager(database, "http://provider.invalid", pool_size=1)
            now = time.time()
            with manager.connection(write=True) as db:
                db.execute(
                    "INSERT INTO proxy_addresses(address, expires_at, created_at) VALUES(?,?,?)",
                    ("114.106.134.52:35152", now + 300, now),
                )

            original_connection = manager.connection
            write_transactions = []

            @contextmanager
            def tracked_connection(write=False):
                if write:
                    write_transactions.append(True)
                with original_connection(write=write) as db:
                    yield db

            with patch.object(manager, "connection", tracked_connection):
                self.assertFalse(manager.replenish(time.monotonic() + 5))

            self.assertEqual(write_transactions, [])

    def test_idle_maintenance_uses_read_only_transaction(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "proxy.db")
            manager = ProxyManager(database, "http://provider.invalid")
            original_connection = manager.connection
            write_transactions = []

            @contextmanager
            def tracked_connection(write=False):
                if write:
                    write_transactions.append(True)
                with original_connection(write=write) as db:
                    yield db

            with patch.object(manager, "connection", tracked_connection):
                self.assertFalse(manager.maintain_once())

            self.assertEqual(write_transactions, [])

    def test_maintenance_still_cleans_expired_windows_and_uses(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "proxy.db")
            manager = ProxyManager(database, "http://provider.invalid")
            now = time.time()
            with manager.connection(write=True) as db:
                db.execute(
                    "INSERT INTO proxy_platform_windows(platform, until_at) VALUES(?,?)",
                    ("快手", now - 1),
                )
                db.execute(
                    "INSERT INTO proxy_active_uses(token, until_at) VALUES(?,?)",
                    ("expired-token", now - 1),
                )

            self.assertFalse(manager.maintain_once())
            with manager.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM proxy_platform_windows").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM proxy_active_uses").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
