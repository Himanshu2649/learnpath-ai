"""Which commit is running (for /api/health), so a deploy or rollback can be checked from outside.

Render sets RENDER_GIT_COMMIT for Git-backed services. Only a hex commit hash is ever returned
(short form, as in `git log --oneline`); anything else — missing locally, empty, or unexpected
text — becomes "unknown", so no other environment content can leak through this field.
"""

import os
import re

SHORT = 7


def running_commit() -> str:
    value = os.environ.get("RENDER_GIT_COMMIT", "").strip().lower()
    return value[:SHORT] if re.fullmatch(r"[0-9a-f]{7,40}", value) else "unknown"
