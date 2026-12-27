# SPDX-License-Identifier: LGPL-3.0-only

"""Resolve nested YAML includes and retain the paths read by one load."""

from pathlib import Path

import yaml

from doorstop import common
from doorstop.common import DoorstopError


def load_config(text, path):
    """Return parsed configuration and the root and included filenames."""
    stack = [Path(path)]
    sources = {str(path)}

    class IncludeLoader(yaml.SafeLoader):
        """Keep include handling local to this document."""

    def include(loader, node):
        container = stack[-1]
        filename = container.parent / loader.construct_scalar(node)
        if filename.resolve() in (parent.resolve() for parent in stack):
            raise DoorstopError(f"cyclic include in '{container}': {filename}")
        stack.append(filename)
        sources.add(str(filename))
        try:
            with filename.open(encoding="utf-8") as stream:
                return yaml.load(stream, Loader=IncludeLoader)
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise DoorstopError(f"include in '{container}' failed: {exc}") from exc
        finally:
            stack.pop()

    IncludeLoader.add_constructor("!include", include)
    data = common.load_yaml(text, path, loader=IncludeLoader)
    return data, tuple(sorted(sources))
