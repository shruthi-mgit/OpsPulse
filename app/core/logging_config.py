import os
import sys
import time
from pathlib import Path
from datetime import datetime
import logging
from logging.handlers import TimedRotatingFileHandler
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


class ExactDailyRotatingFileHandler(TimedRotatingFileHandler):
    """
    Rotates daily at midnight and formats filenames directly as:
    <log_dir>/<prefix>_YYYY-MM-DD.log
    """
    def __init__(self, log_dir, prefix="opspulse", backup_count=60, encoding="utf-8"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.prefix = prefix
        self.current_date = datetime.now().strftime("%Y-%m-%d")
        file_path = str(self.log_dir / f"{prefix}_{self.current_date}.log")
        super().__init__(
            filename=file_path,
            when="midnight",
            interval=1,
            backupCount=backup_count,
            encoding=encoding
        )

    def doRollover(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        self.current_date = datetime.now().strftime("%Y-%m-%d")
        self.baseFilename = os.path.abspath(
            str(self.log_dir / f"{self.prefix}_{self.current_date}.log")
        )
        if not self.delay:
            self.stream = self._open()

        # Properly advance rolloverAt to the next midnight so it does not trigger on every emit
        currentTime = int(time.time())
        newRolloverAt = self.computeRollover(currentTime)
        while newRolloverAt <= currentTime:
            newRolloverAt = newRolloverAt + self.interval
        self.rolloverAt = newRolloverAt

        # Clean up log files older than backupCount
        if self.backupCount > 0:
            for s in self.getFilesToDelete():
                try:
                    os.remove(s)
                except Exception:
                    pass

    def getFilesToDelete(self):
        """
        Determine the list of log files to delete based on prefix and backupCount.
        """
        dir_name = str(self.log_dir)
        try:
            file_names = os.listdir(dir_name)
        except Exception:
            return []
        result = []
        prefix = f"{self.prefix}_"
        suffix = ".log"
        for file_name in file_names:
            if file_name.startswith(prefix) and file_name.endswith(suffix):
                result.append(os.path.join(dir_name, file_name))
        if len(result) <= self.backupCount:
            return []
        result.sort()
        return result[: len(result) - self.backupCount]


class StreamTee:
    """
    Tees standard streams so output goes to the original console/terminal untouched (if present),
    and buffered lines are forwarded to the file logger with timestamp and level.
    Includes recursion protection to prevent infinite loops if logging errors write back to stream.
    """
    def __init__(self, original_stream, log_func, tag="STDOUT"):
        self.original_stream = original_stream
        self.log_func = log_func
        self.tag = tag
        self._buffer = ""
        self._is_logging = False

    def write(self, data):
        # 1. Write to original terminal stream if available
        if self.original_stream is not None:
            try:
                self.original_stream.write(data)
                self.original_stream.flush()
            except Exception:
                pass

        # 2. Buffer lines and send to file logger (with recursion prevention)
        if self._is_logging:
            return

        self._buffer += str(data)
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.rstrip("\r")
            if line.strip():
                try:
                    self._is_logging = True
                    self.log_func(line)
                except Exception:
                    pass
                finally:
                    self._is_logging = False

    def flush(self):
        if self.original_stream is not None:
            try:
                self.original_stream.flush()
            except Exception:
                pass
        if not self._is_logging and self._buffer.strip():
            try:
                self._is_logging = True
                self.log_func(self._buffer.strip())
            except Exception:
                pass
            finally:
                self._is_logging = False
            self._buffer = ""

    def isatty(self):
        if self.original_stream is not None:
            return getattr(self.original_stream, "isatty", lambda: False)()
        return False

    def fileno(self):
        if self.original_stream is not None:
            return getattr(self.original_stream, "fileno", lambda: None)()
        return None

    @property
    def encoding(self):
        if self.original_stream is not None:
            return getattr(self.original_stream, "encoding", "utf-8") or "utf-8"
        return "utf-8"

    @property
    def errors(self):
        if self.original_stream is not None:
            return getattr(self.original_stream, "errors", "backslashreplace") or "backslashreplace"
        return "backslashreplace"


class SafeStreamHandler(logging.StreamHandler):
    """
    Console StreamHandler that safely handles Unicode characters on Windows consoles without crashing,
    and safely ignores None streams in headless / service environments.
    """
    def emit(self, record):
        if self.stream is None:
            return
        try:
            msg = self.format(record)
            stream = self.stream
            encoding = getattr(stream, "encoding", None) or "utf-8"
            safe_msg = msg.encode(encoding, errors="replace").decode(encoding)
            stream.write(safe_msg + self.terminator)
            self.flush()
        except Exception:
            self.handleError(record)


def get_documents_folder() -> Path:
    """
    Returns the user's real Documents folder path, handling Windows OneDrive redirection.
    """
    try:
        import ctypes.wintypes
        CSIDL_PERSONAL = 5
        SHGFP_TYPE_CURRENT = 0
        buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_PERSONAL, None, SHGFP_TYPE_CURRENT, buf)
        if buf.value and os.path.exists(buf.value):
            return Path(buf.value)
    except Exception:
        pass

    for env_var in ("OneDriveCommercial", "OneDriveConsumer", "OneDrive"):
        onedrive = os.getenv(env_var)
        if onedrive:
            onedrive_docs = Path(onedrive) / "Documents"
            if onedrive_docs.exists():
                return onedrive_docs

    return Path.home() / "Documents"


def setup_daily_logging(log_dir=None, prefix="opspulse"):
    """
    Initializes daily rotating log files and terminal stream tee.
    All loggers (root, uvicorn, fastapi) and all print() calls are routed
    both to the terminal (if available) and to the current day's log file with date and time.
    """
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    except Exception:
        pass

    if log_dir is None:
        env_log_dir = os.getenv("LOG_DIR")
        if env_log_dir:
            log_dir = Path(env_log_dir)
        else:
            # 1. Primary: Place logs inside "logs" folder next to the executable (deployment) or project root (dev)
            if getattr(sys, "frozen", False):
                base_dir = Path(sys.executable).resolve().parent
            else:
                base_dir = Path(__file__).resolve().parent.parent.parent

            candidate = base_dir / "logs"
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                log_dir = candidate
            except Exception:
                # Fallback to Documents only if local directory is write-protected
                try:
                    log_dir = get_documents_folder() / "opspulse" / "dailylogs"
                    log_dir.mkdir(parents=True, exist_ok=True)
                except Exception:
                    log_dir = Path("logs")
                    log_dir.mkdir(parents=True, exist_ok=True)
    else:
        log_dir = Path(log_dir)

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        log_dir = Path("logs")
        log_dir.mkdir(parents=True, exist_ok=True)

    log_format = "%(asctime)s | %(levelname)-8s | %(name)-18s | %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(log_format, datefmt=date_format)

    # 1. Daily Rotating File Handler
    file_handler = ExactDailyRotatingFileHandler(
        log_dir=log_dir,
        prefix=prefix,
        backup_count=60,
        encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    # Preserve original streams, unwrapping if already wrapped by StreamTee
    orig_stdout = sys.__stdout__ if sys.__stdout__ is not None else sys.stdout
    if isinstance(orig_stdout, StreamTee):
        orig_stdout = orig_stdout.original_stream

    orig_stderr = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
    if isinstance(orig_stderr, StreamTee):
        orig_stderr = orig_stderr.original_stream

    handlers_for_root = [file_handler]
    handlers_for_uvicorn = [file_handler]

    # 2. Console Handler (only added if terminal stdout is actually present)
    if orig_stdout is not None:
        console_handler = SafeStreamHandler(orig_stdout)
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)
        handlers_for_root.append(console_handler)
        handlers_for_uvicorn.append(console_handler)

    # 3. Configure Root Logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    for h in handlers_for_root:
        root_logger.addHandler(h)

    # 4. Third-party logger levels
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("watchfiles").setLevel(logging.WARNING)

    # 5. Configure Uvicorn Loggers
    for uvicorn_name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        u_log = logging.getLogger(uvicorn_name)
        u_log.handlers.clear()
        for h in handlers_for_uvicorn:
            u_log.addHandler(h)
        u_log.setLevel(logging.INFO)
        u_log.propagate = False

    # 6. Dedicated loggers for raw terminal stdout and stderr (FILE ONLY to prevent console duplicate)
    stdout_logger = logging.getLogger("terminal")
    stdout_logger.setLevel(logging.INFO)
    stdout_logger.handlers.clear()
    stdout_logger.addHandler(file_handler)
    stdout_logger.propagate = False

    stderr_logger = logging.getLogger("stderr")
    stderr_logger.setLevel(logging.ERROR)
    stderr_logger.handlers.clear()
    stderr_logger.addHandler(file_handler)
    stderr_logger.propagate = False

    # 7. Safely redirect sys.stdout and sys.stderr (avoid re-wrapping if already wrapped)
    if orig_stdout is not None and not isinstance(sys.stdout, StreamTee):
        sys.stdout = StreamTee(orig_stdout, stdout_logger.info, "STDOUT")
    if orig_stderr is not None and not isinstance(sys.stderr, StreamTee):
        sys.stderr = StreamTee(orig_stderr, stderr_logger.error, "STDERR")

    return str(file_handler.baseFilename)


class APILoggingMiddleware(BaseHTTPMiddleware):
    """
    Middleware that records every incoming API request and response in the daily log file.
    """
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        client_ip = request.client.host if request.client else "unknown"
        method = request.method
        path = request.url.path

        api_logger = logging.getLogger("api")
        api_logger.info(f"--> {method} {path} | Client: {client_ip}")

        try:
            response = await call_next(request)
            duration = (time.time() - start_time) * 1000
            api_logger.info(
                f"<-- {method} {path} | Status: {response.status_code} | Duration: {duration:.1f}ms"
            )
            return response
        except Exception as exc:
            duration = (time.time() - start_time) * 1000
            api_logger.error(
                f"<-- {method} {path} | Error: {exc} | Duration: {duration:.1f}ms"
            )
            raise
