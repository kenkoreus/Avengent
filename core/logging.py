"""Structured application events."""

import json
import logging


def log(event, error=None, **fields):
    if error:
        fields["error_type"] = type(error).__name__
    logging.log(logging.ERROR if error else logging.INFO, json.dumps({"event": event, **fields}))
