"""Reading a YAML file, with the fast reader where Python has it: a games folder's notes take a
tenth of the time, and a page is waiting for them."""

from pathlib import Path

import yaml

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def read(path: str | Path):
    """What's in the file (None if it's empty). Raises OSError or yaml.YAMLError."""
    return yaml.load(Path(path).read_text(encoding="utf-8"), LOADER)
