"""Checks a games list:  uv run python -m gamemaster.night check data/games.yaml"""

import sys

import yaml

from .draw import KINDS
from .games_list import read_file


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "check":
        print("usage: python -m gamemaster.night check FILE", file=sys.stderr)
        return 2
    try:
        games = read_file(argv[1])
    except (OSError, ValueError, yaml.YAMLError) as err:
        print(err, file=sys.stderr)
        return 1
    kinds = {kind: sum(kind in g["play"] for g in games) for kind in KINDS}
    print(f"{argv[1]}: {sum(g['group'] for g in games)} group games, {sum(not g['group'] for g in games)} challenges ("
          + ", ".join(f"{n} {kind}" for kind, n in kinds.items()) + "), all fine")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
