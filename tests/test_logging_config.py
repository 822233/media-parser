import tempfile
import unittest
from pathlib import Path

from configs.logging_config import _MultiProcessRotatingFileHandler


class LoggingHandlerTest(unittest.TestCase):
    def test_multiprocess_rotating_handler_retains_lock_support(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "application.log"
            handler = _MultiProcessRotatingFileHandler(
                str(path), maxBytes=1024, backupCount=2, encoding="utf-8"
            )
            try:
                self.assertEqual(handler._lock_path, f"{handler.baseFilename}.lock")
                self.assertTrue(callable(handler._reopen_if_rotated))
            finally:
                handler.close()


if __name__ == "__main__":
    unittest.main()
