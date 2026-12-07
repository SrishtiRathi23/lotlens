"""Shared request helpers: one SQLite connection per request."""
from __future__ import annotations

from typing import Iterator

import sqlite3

from .. import db


def get_con() -> Iterator[sqlite3.Connection]:
    with db.session() as con:
        yield con
