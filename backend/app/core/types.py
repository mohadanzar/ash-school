import re
from typing import Annotated

from pydantic import AfterValidator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _check_email(v: str) -> str:
    v = v.strip()
    if not _EMAIL_RE.match(v) or len(v) > 150:
        raise ValueError("Not a valid email address")
    return v


# Lenient on purpose: pydantic's EmailStr rejects internal domains such as school.local
Email = Annotated[str, AfterValidator(_check_email)]
