"""Downloads the quiz-show clues ahead of time (about 80 MB):  uv run python -m gamemaster.peril"""

import os
import sys
from pathlib import Path

from ..paths import DATA
from .clues import db_path, download, open_clues


def main() -> None:
    default = os.environ.get("GM_DATA") or DATA
    data_dir = Path(sys.argv[1] if len(sys.argv) > 1 else default)
    print("Downloading the quiz-show clues (about 80 MB, first time only)...")
    download(data_dir)
    with open_clues(data_dir) as conn:
        for level in ("single", "double"):
            n = conn.execute("SELECT COUNT(*) FROM category WHERE level = ?", (level,)).fetchone()[0]
            print(f"  {level.title()} Peril categories: {n:,}")
        print(f"  Final Peril clues: {conn.execute('SELECT COUNT(*) FROM final').fetchone()[0]:,}")
    print(f"Saved to {db_path(data_dir)}")


if __name__ == "__main__":
    main()
