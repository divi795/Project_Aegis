import json
import logging
import sys
from datetime import datetime, timezone

_STANDARD_LOG_ATTRS = frozenset(
	{
		"args",
		"asctime",
		"created",
		"exc_info",
		"exc_text",
		"filename",
		"funcName",
		"levelname",
		"levelno",
		"lineno",
		"module",
		"msecs",
		"message",
		"msg",
		"name",
		"pathname",
		"process",
		"processName",
		"relativeCreated",
		"stack_info",
		"thread",
		"threadName",
		"taskName",
	}
)


class JsonLogFormatter(logging.Formatter):
	"""Format log records as single-line structured JSON objects."""

	def format(self, record: logging.LogRecord) -> str:
		payload: dict[str, object] = {
			"timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
			"level": record.levelname,
			"logger": record.name,
			"message": record.getMessage(),
		}
		for key, value in record.__dict__.items():
			if key not in _STANDARD_LOG_ATTRS and not key.startswith("_"):
				payload[key] = value
		if record.exc_info:
			payload["exception"] = self.formatException(record.exc_info)
		return json.dumps(payload, default=str, separators=(",", ":"))


def configure_logging(level: int = logging.INFO) -> None:
	"""Configure consistent structured JSON logging for Project Aegis."""
	root_logger = logging.getLogger("aegis")
	if root_logger.handlers:
		root_logger.setLevel(level)
		return

	handler = logging.StreamHandler(sys.stdout)
	handler.setFormatter(JsonLogFormatter())
	root_logger.addHandler(handler)
	root_logger.setLevel(level)


def get_logger(name: str) -> logging.Logger:
	configure_logging()
	return logging.getLogger(f"aegis.{name}")
