"""Read-only comparison against an explicitly supplied release baseline."""

import hashlib
import json
from pathlib import Path
import re

from .errors import ValidationError


def verify_release(baseline: Path) -> dict:
    try:
        with baseline.open("rb") as stream:
            payload = stream.read(1_048_577)
        if len(payload) > 1_048_576:
            raise ValueError
        data = json.loads(payload)
        entries = data["files"]
        if not isinstance(entries, dict) or not entries or len(entries) > 10000:
            raise ValueError
        if any(not isinstance(path, str) or not Path(path).is_absolute() or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for path, digest in entries.items()):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise ValidationError(code="invalid_release_baseline") from None
    counts = {"checked": len(entries), "unchanged": 0, "changed": 0, "unreadable": 0}
    for path, expected in entries.items():
        try:
            digest = hashlib.sha256()
            with Path(path).open("rb") as stream:
                for block in iter(lambda: stream.read(131072), b""):
                    digest.update(block)
        except OSError:
            counts["unreadable"] += 1
            continue
        counts["unchanged" if digest.hexdigest() == expected else "changed"] += 1
    return {"status": "match" if counts["unchanged"] == counts["checked"] else "different", **counts}
