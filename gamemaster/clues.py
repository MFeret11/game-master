"""Real quiz-show clues for the Peril! round (SPEC §6.1).

The clues come from a public dataset (jwolle1/jeopardy_clue_dataset). They are
never committed: the first time they're needed, the app downloads the file,
keeps only what a party board can use, and saves that in data/clues.db.

Get them ahead of time (at home, with internet):

    python -m gamemaster.clues

What's kept:
- Regular episodes only (no tournaments), from FIRST_YEAR on.
- Full categories: all 5 clues of one category from one episode, so every
  column on our board is a real, tested set that gets harder row by row.
- No clue that depends on video or a person on stage (starts with "(").
- No category with a clue that points at something on the show's screen. The
  dataset has only the words, no pictures or clips, and doesn't mark these, so
  they're spotted by how they're worded (MEDIA_CLUE, MEDIA_CATEGORY, MEDIA_NOTE).
- Final Peril clues, for the finale.

Boards draw first from the categories someone has read through and approved
(data/peril-approved.txt, one key per line; never committed, like the clues),
then from the rest once those run out. No file, and every category counts the same.

Even the show's first round is hard: it's written for contestants who passed a test.
data/peril-easy.yaml is a hand-picked list for a casual crowd, with its clues in it:
    categories: [{key, name, note, clues: [[text, response] x 5]}]
    finals: [keys of easy Final Peril clues in clues.db]
The clues are in the list's own order, easiest first; boards never reach the fifth, a spare.
Without it, easy columns are first-round ones.
"""

from __future__ import annotations

import csv
import os
import re
import sqlite3
import sys
import tempfile
import urllib.request
from pathlib import Path

import yaml

# Pinned to a release tag, so the file never changes under us.
SOURCE_URL = (
    "https://raw.githubusercontent.com/jwolle1/jeopardy_clue_dataset/v42/combined_season1-42.tsv"
)
SOURCE_NAME = "jwolle1/jeopardy_clue_dataset v42"

APPROVED_FILE = "peril-approved.txt"
EASY_FILE = "peril-easy.yaml"
EASY = "easy"              # a level of its own, next to the rounds' "single" and "double"

FIRST_YEAR = 2015          # older clues lean on dated pop culture
CLUES_PER_CATEGORY = 5

# Words that point at a picture, clip or sound the room can't see or hear. This drops
# some harmless clues too ("sold here since 1950"); there are thousands to spare.
# Changing any of these? Raise MEDIA_FILTER so clue files already saved are cleaned again.
MEDIA_FILTER = "1"
MEDIA_CLUE = re.compile(
    r"""\bhere\b                                                  # "the garment being worn here"
      | \[                                                       # "[Listen.]", "[engine revving]"
      | \btake\ a\ (?:look|listen)\b
      | \b(?:look\ at|check\ out|listen\ to)\ (?:this|these|those|him|her|them)\b
      | \b(?:get\ a\ load\ of|feast\ your\ eyes)\b
      | \byou(?:'re|\ are)\ (?:seeing|hearing|looking\ at)\b
      | \b(?:seen|shown|pictured)\ (?:on\ the\ (?:left|right)|above|below|before)\b
      | \bnot\ pictured\b
      | \b(?:this|these)\ (?:photo|picture|image|clip|video|audio|map|diagram|footage|graph)s?\b(?!\ (?:game|app))
    """, re.IGNORECASE | re.VERBOSE)
MEDIA_CATEGORY = re.compile(r"\bpictures?\ the\b|\bphotos?\b|\bvisual\b", re.IGNORECASE)
MEDIA_NOTE = re.compile(r"\bshow you\b|\bclips\b|\blook at the\b|\btwo pictures\b|\bmonitor\b", re.IGNORECASE)

# A clue set before most players were born: a year before 1980, an early century, B.C.
# Categories with OLD_CLUES or more of these are only drawn once the others run out.
OLD_CLUE = re.compile(r"\b(?:1[0-8]\d\d|19[0-7]\d)s?\b|\b\d+ [AB]\.[CD]\.|\b1?\dth[- ]c(?:entury|\.)|'[2-7]0s\b", re.IGNORECASE)
OLD_CLUES = 2

# The dataset's round numbers.
ROUND_LEVEL = {"1": "single", "2": "double"}
FINAL_ROUND = "3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS category (
    id        INTEGER PRIMARY KEY,
    key       TEXT NOT NULL UNIQUE,   -- air date | round | name: one real category
    level     TEXT NOT NULL CHECK (level IN ('single', 'double')),
    name      TEXT NOT NULL,
    note      TEXT NOT NULL DEFAULT '',
    air_date  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clue (
    category_id  INTEGER NOT NULL REFERENCES category(id),
    row          INTEGER NOT NULL,    -- 1 (easiest) to 5 (hardest)
    text         TEXT NOT NULL,
    response     TEXT NOT NULL,
    PRIMARY KEY (category_id, row)
);
CREATE TABLE IF NOT EXISTS final (
    id        INTEGER PRIMARY KEY,
    key       TEXT NOT NULL UNIQUE,
    category  TEXT NOT NULL,
    text      TEXT NOT NULL,
    response  TEXT NOT NULL,
    air_date  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    name   TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


class CluesMissing(Exception):
    """The clues haven't been downloaded and the download failed."""


def db_path(data_dir: Path) -> Path:
    return Path(data_dir) / "clues.db"


def is_ready(data_dir: Path) -> bool:
    path = db_path(data_dir)
    if not path.exists():
        return False
    with sqlite3.connect(path) as conn:
        try:
            return conn.execute("SELECT value FROM meta WHERE name = 'source'").fetchone() is not None
        except sqlite3.DatabaseError:
            return False


def open_clues(data_dir: Path) -> sqlite3.Connection:
    """The clue database, downloading it first if needed."""
    if not is_ready(data_dir):
        download(data_dir)
    conn = sqlite3.connect(db_path(data_dir), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    drop_media_clues(conn)
    approved = Path(data_dir) / APPROVED_FILE
    lines = approved.read_text(encoding="utf-8").splitlines() if approved.exists() else []
    conn.execute("CREATE TEMP TABLE approved (key TEXT PRIMARY KEY)")
    conn.executemany("INSERT OR IGNORE INTO approved VALUES (?)",
                     [(line,) for line in lines if line and not line.startswith("#")])
    _add_easy(conn, Path(data_dir) / EASY_FILE)
    old: dict[int, int] = {}
    for category_id, text in conn.execute("SELECT category_id, text FROM clue"):
        if OLD_CLUE.search(text):
            old[category_id] = old.get(category_id, 0) + 1
    conn.execute("CREATE TEMP TABLE old (key TEXT PRIMARY KEY)")
    conn.executemany("INSERT INTO old SELECT key FROM category WHERE id = ?",
                     [(category_id,) for category_id, n in old.items() if n >= OLD_CLUES])
    conn.commit()
    return conn


def _add_easy(conn: sqlite3.Connection, path: Path) -> None:
    """The easy list: its categories join the others, and their keys go in the "easy" table."""
    easy = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    conn.execute("CREATE TEMP TABLE easy (key TEXT PRIMARY KEY)")
    for category in easy.get("categories", []):
        if len(category["clues"]) != CLUES_PER_CATEGORY:
            raise ValueError(f"{path}: {category['name']} needs {CLUES_PER_CATEGORY} clues")
        conn.execute("INSERT OR IGNORE INTO easy VALUES (?)", (category["key"],))
        known = conn.execute("SELECT id FROM category WHERE key = ?", (category["key"],)).fetchone()
        if known:    # the list's own order counts, not the show's
            category_id = known["id"]
            conn.execute("DELETE FROM clue WHERE category_id = ?", (category_id,))
        else:
            category_id = conn.execute(
                "INSERT INTO category (key, level, name, note, air_date) VALUES (?, 'single', ?, ?, '')",
                (category["key"], category["name"], category["note"])).lastrowid
        for row, (text, response) in enumerate(category["clues"], start=1):
            conn.execute("INSERT INTO clue (category_id, row, text, response) VALUES (?, ?, ?, ?)",
                         (category_id, row, text, response))
    conn.executemany("INSERT OR IGNORE INTO easy VALUES (?)", [(key,) for key in easy.get("finals", [])])


def is_easy(conn: sqlite3.Connection, key: str) -> bool:
    return conn.execute("SELECT 1 FROM easy WHERE key = ?", (key,)).fetchone() is not None


def shuffled(conn: sqlite3.Connection, table: str, level: str | None = None):
    """Every category (of one level) or final in random order: the approved ones first, the old-dated last.

    Level "easy": the easy list, then first-round ones once it runs out.
    """
    if level == EASY:
        yield from conn.execute(f"SELECT * FROM {table} WHERE key IN (SELECT key FROM easy) ORDER BY random()")
        level = "single" if table == "category" else None
    where, values = ("WHERE level = ?", (level,)) if level else ("", ())
    yield from conn.execute(   # table is "category" or "final", never from a request
        f"SELECT * FROM {table} {where} ORDER BY key IN (SELECT key FROM old), key IN (SELECT key FROM approved) DESC, random()", values)


def drop_media_clues(conn: sqlite3.Connection) -> int:
    """Remove every category and final that needs a picture, clip or sound. Returns how many.

    Runs once per clue file, also on files saved before this filter existed, so
    an update never has to download the clues again.
    """
    done = conn.execute("SELECT value FROM meta WHERE name = 'media_filter'").fetchone()
    if done and done[0] == MEDIA_FILTER:
        return 0
    categories = {row[0] for row in conn.execute("SELECT id, name, note FROM category")
                  if MEDIA_CATEGORY.search(row[1]) or MEDIA_NOTE.search(row[2])}
    categories |= {row[0] for row in conn.execute("SELECT category_id, text FROM clue") if MEDIA_CLUE.search(row[1])}
    finals = {row[0] for row in conn.execute("SELECT id, category, text FROM final")
              if MEDIA_CATEGORY.search(row[1]) or MEDIA_CLUE.search(row[2])}
    with conn:
        conn.executemany("DELETE FROM clue WHERE category_id = ?", [(i,) for i in categories])
        conn.executemany("DELETE FROM category WHERE id = ?", [(i,) for i in categories])
        conn.executemany("DELETE FROM final WHERE id = ?", [(i,) for i in finals])
        conn.execute("INSERT OR REPLACE INTO meta (name, value) VALUES ('media_filter', ?)", (MEDIA_FILTER,))
    return len(categories) + len(finals)


def download(data_dir: Path, url: str = SOURCE_URL) -> None:
    """Fetch the dataset and import it. The raw file is deleted afterwards."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=data_dir, suffix=".tsv", delete=False) as tmp:
        raw = Path(tmp.name)
    try:
        try:
            urllib.request.urlretrieve(url, raw)
        except OSError as err:
            raise CluesMissing(
                "Couldn't download the quiz-show clues. Check the internet connection and try again."
            ) from err
        import_tsv(raw, data_dir)
    finally:
        raw.unlink(missing_ok=True)


def import_tsv(tsv: Path, data_dir: Path, source: str = SOURCE_NAME) -> dict:
    """Build data/clues.db from a dataset file. Returns counts, for the log."""
    groups: dict[tuple[str, str, str], list[dict]] = {}
    finals: list[dict] = []
    with open(tsv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if not _usable(row):
                continue
            if row["round"] == FINAL_ROUND:
                finals.append(row)
            elif row["round"] in ROUND_LEVEL:
                groups.setdefault((row["air_date"], row["round"], row["category"]), []).append(row)

    # Write to a new file and swap it in, so a failed import never leaves half a database.
    final_path = db_path(data_dir)
    temp_path = final_path.with_suffix(".db.new")
    temp_path.unlink(missing_ok=True)
    conn = sqlite3.connect(temp_path)
    counts = {"single": 0, "double": 0, "final": 0}
    try:
        conn.executescript(SCHEMA)
        for (air_date, rnd, name), rows in groups.items():
            if not _full_category(rows):
                continue
            level = ROUND_LEVEL[rnd]
            category_id = conn.execute(
                "INSERT INTO category (key, level, name, note, air_date) VALUES (?, ?, ?, ?, ?)",
                (f"{air_date}|{rnd}|{name}", level, clean(name), clean_note(rows[0]["comments"]), air_date),
            ).lastrowid
            for number, row in enumerate(sorted(rows, key=lambda r: int(r["clue_value"])), start=1):
                conn.execute(
                    "INSERT INTO clue (category_id, row, text, response) VALUES (?, ?, ?, ?)",
                    (category_id, number, clean(row["answer"]), clean(row["question"])),
                )
            counts[level] += 1
        for row in finals:
            conn.execute(
                "INSERT OR IGNORE INTO final (key, category, text, response, air_date) VALUES (?, ?, ?, ?, ?)",
                (f"{row['air_date']}|3|{row['category']}", clean(row["category"]),
                 clean(row["answer"]), clean(row["question"]), row["air_date"]),
            )
            counts["final"] += 1
        conn.execute("INSERT INTO meta (name, value) VALUES ('source', ?)", (source,))
        conn.commit()
    finally:
        conn.close()
    temp_path.replace(final_path)
    return counts


def _usable(row: dict) -> bool:
    return (
        row["air_date"] >= str(FIRST_YEAR)
        and not row["notes"]                       # notes mark tournaments and special games
        and row["answer"].strip() and row["question"].strip()
        and not row["answer"].lstrip().startswith("(")  # "(Sarah of the Clue Crew shows ...)"
    )


def _full_category(rows: list[dict]) -> bool:
    """Exactly five clues with five different values, so nothing is missing."""
    return len(rows) == CLUES_PER_CATEGORY and len({r["clue_value"] for r in rows}) == CLUES_PER_CATEGORY


def clean(text: str) -> str:
    """The dataset escapes quotes as \\" and \\'."""
    return text.replace('\\"', '"').replace("\\'", "'").strip()


def clean_note(comment: str) -> str:
    """'(Alex: Each response starts with "O".)' becomes 'Each response starts with "O".'"""
    return re.sub(r"\(\w+: ([^)]*)\)", r"\1", clean(comment)).strip()


def main() -> None:
    default = os.environ.get("GM_DATA") or Path(__file__).resolve().parent.parent / "data"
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
