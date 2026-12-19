"""
Central logging setup. Logs requests and errors to stdout (captured by
whatever platform runs the app - console in dev, platform logs in
production). Never logs secrets: request bodies containing a question are
logged, but API keys/tokens are never in scope of anything logged here,
since they live only in app.config and are never passed through a logger.
"""

import logging
import sys


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # Quiet noisy third-party loggers down to warnings only.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("groq").setLevel(logging.WARNING)


logger = logging.getLogger("ai_accountant")
