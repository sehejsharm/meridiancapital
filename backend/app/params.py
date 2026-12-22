"""What a request may carry, and what a download may be called: one definition for every route.

A pattern alone passes "2026-02-30", and an algorithm's id ends up in file names, paths and headers: an odd value
is the caller's mistake (422) here, not an error (500) somewhere further on.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def real_day(v: str) -> str:
    d = date.fromisoformat(v)                 # a day no calendar has: ValueError, answered 422
    if not 2000 <= d.year < 2200:             # the day after 9999-12-31 is an error, not a date
        raise ValueError("the date is out of range")
    return v


# "2026-12-22": the shape, a day that exists, and a year this desk can have.
Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(real_day)]

# An algorithm named in a query: any id on record, and never a path or a control character.
AlgoId = Annotated[str, StringConstraints(max_length=80, pattern=r"^[^\x00-\x1f\x7f/\\]*$")]

# A NEW algorithm's id. It becomes a folder, file names and a process argument, so it has the shape a name is
# given (algo_store.slugify). Ids already on record are left as they are.
NEW_ALGO_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def attachment(name: str) -> dict[str, str]:
    """The header that names a download, whatever the name was made from: headers carry plain ASCII only."""
    return {"Content-Disposition": f'attachment; filename="{_UNSAFE_NAME.sub("_", name)[:150]}"'}


def csv_text(value) -> str:
    """Text a spreadsheet will show and not run: a leading = + - @ (or tab, or return) is prefixed with '.
    For text only: a negative number written as a number stays one."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_row(values) -> list:
    """A row for csv.writer with csv_text() on its text and its numbers untouched."""
    return [csv_text(v) if isinstance(v, str) else v for v in values]
