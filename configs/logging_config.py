import logging
import os
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler

try:
    import fcntl
except ImportError:  # Windows 等非 POSIX 环境优雅降级
    fcntl = None

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

log_path = Path("logs/media_parser.log")
LOG_FORMAT = "%(asctime)s - %(levelname)s - %(name)s:%(lineno)d - %(message)s"


class _MultiProcessRotatingFileHandler(RotatingFileHandler):
    """基于文件锁与 inode 检测的轻量多进程安全日志轮转处理器。"""

    def __init__(self, filename, *args, **kwargs):
        super().__init__(filename, *args, **kwargs)
        self._lock_path = f"{self.baseFilename}.lock"

    def _reopen_if_rotated(self):
        if self.stream is None:
            return
        try:
            current_ino = os.stat(self.baseFilename).st_ino
            stream_ino = os.fstat(self.stream.fileno()).st_ino
            if current_ino != stream_ino:
                self.stream.close()
                self.stream = self._open()
        except OSError:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = self._open()

    def emit(self, record):
        if fcntl is None:
            return super().emit(record)
        try:
            with open(self._lock_path, "a", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    self._reopen_if_rotated()
                    super().emit(record)
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        except OSError:
            super().emit(record)

_VALID_LOG_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "WARN": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def _resolve_log_level(raw_level):
    name = (raw_level or "").strip().upper()
    if name in _VALID_LOG_LEVELS:
        return _VALID_LOG_LEVELS[name]
    if name:
        sys.stderr.write(f"[Warning] 无效的 LOG_LEVEL={raw_level!r}，已回退为 INFO\n")
    return logging.INFO


def _resolve_log_to_file(raw_value):
    value = (raw_value or "").strip().lower()
    if not value or value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    sys.stderr.write(f"[Warning] 无效的 LOG_TO_FILE={raw_value!r}，已回退为 true\n")
    return True


handlers = [logging.StreamHandler(sys.stdout)]
if _resolve_log_to_file(os.getenv("LOG_TO_FILE")):
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            _MultiProcessRotatingFileHandler(
                str(log_path),
                maxBytes=10 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
        )
    except (PermissionError, OSError) as error:
        sys.stderr.write(f"[Warning] 日志文件无写入权限，已降级为仅控制台日志输出: {error}\n")

logging.basicConfig(
    level=_resolve_log_level(os.getenv("LOG_LEVEL")),
    format=LOG_FORMAT,
    handlers=handlers,
)


def get_logger(name: str) -> logging.Logger:
    """
    获取项目命名空间下的模块 logger。
    推荐用法：在每个模块开头使用
    from configs.logging_config import get_logger
    logger = get_logger(__name__)
    """
    return logging.getLogger(f"media_parser.{name}")
