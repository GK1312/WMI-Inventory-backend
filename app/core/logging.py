# Configures structlog to emit structured JSON logs. Called once, at import
# time of app/main.py, before anything else logs a line.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/core; no forward-referenced hints actually needed here
)

import logging  # stdlib logging, which structlog's PrintLoggerFactory/basicConfig sit on top of
import sys  # sys.stdout, the stream logs are written to

import structlog  # the structured logging library used everywhere in the app instead of bare print()/logging

from app.core.config import settings  # settings.LOG_LEVEL controls the effective log level


def configure_logging() -> None:
    """Structured JSON logs so one IP's path (api -> C1 -> C2 -> C3) can be
    traced end to end via the request_id bound by RequestIDMiddleware.
    Never log secrets - nothing here ever receives a raw password or token."""
    level = getattr(
        logging, settings.LOG_LEVEL
    )  # resolves the string "INFO"/"DEBUG"/etc. to the matching logging.INFO/DEBUG/... integer constant
    logging.basicConfig(
        format="%(message)s", stream=sys.stdout, level=level
    )  # bare stdlib logging just prints whatever structlog already formatted, no extra prefix

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,  # merges in any context bound via bind_contextvars (e.g. request_id) into every log line
            structlog.processors.add_log_level,  # adds a "level" key (info/warning/error) to each event
            structlog.processors.TimeStamper(
                fmt="iso"
            ),  # adds an ISO-8601 "timestamp" key to each event
            structlog.processors.StackInfoRenderer(),  # renders stack_info=True calls into a readable stack trace field
            structlog.processors.format_exc_info,  # renders exc_info (from logger.exception) into a formatted "exception" field
            structlog.processors.JSONRenderer(),  # final step: serializes the whole event dict to a single JSON string
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            level
        ),  # drops log calls below the configured level before they reach the processor chain (cheap filtering)
        context_class=dict,  # the underlying event-dict type structlog builds up before rendering
        logger_factory=structlog.PrintLoggerFactory(),  # the actual sink: prints the rendered line (goes to logging.basicConfig's stdout stream above)
        cache_logger_on_first_use=True,  # perf: freezes each named logger's processor chain after first use instead of re-resolving config every call
    )
