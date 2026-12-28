# SPDX-License-Identifier: LGPL-3.0-only

"""Stage file replacements and restore already-written items on a failed batch."""

import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile


def _replace(path, old, new):
    """Check the original bytes immediately before replacing the item."""
    with NamedTemporaryFile(dir=path.parent, prefix=".ds-stage-", delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(new)
            temp.close()
            staged.chmod(stat.S_IMODE(path.stat().st_mode))
            if path.resolve() != path or path.read_bytes() != old:
                raise ValueError(f"concurrent change to {path.name}")
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


def replace_batch(batch):
    """Replace absolute paths from (path, expected bytes, new bytes) triples.

    Callers must exclude concurrent writers. Each rename is atomic. The batch
    can roll back detected failures but cannot survive a process interruption.
    """
    completed = []
    try:
        for path, old, new in batch:
            _replace(path, old, new)
            completed.append((path, old, new))
    except (OSError, ValueError) as exc:
        failed = []
        for path, old, new in reversed(completed):
            try:
                _replace(path, old=new, new=old)
            except (OSError, ValueError):
                failed.append(str(path))
        if failed:
            raise ValueError(
                f"check files after incomplete rollback: {failed}"
            ) from exc
        raise
