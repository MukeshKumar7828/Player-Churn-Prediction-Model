"""Row-count logging shared by every pipeline step."""

import logging

log = logging.getLogger("churn")


def log_rows(step: str, rows_in: int, rows_out: int) -> None:
    """Log row counts in and out of a step so silent row loss shows up."""
    log.info("%s: rows_in=%d rows_out=%d", step, rows_in, rows_out)
