# SPDX-License-Identifier: LGPL-3.0-only

"""Report stale example references without changing the referenced files."""

from pathlib import Path

from doorstop import DoorstopWarning
from doorstop.assurance import reference_issues


def item_validator(item):
    """Leave both evidence and review stamps untouched during validation."""
    for issue in reference_issues(Path(item.root).resolve(), item):
        yield DoorstopWarning(issue)
