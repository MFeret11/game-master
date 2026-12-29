"""Checks a question file:  uv run python -m gamemaster.survey check games/survey.yaml"""

import sys

import yaml

from .questions import load_bank


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "check":
        print("usage: python -m gamemaster.survey check path/to/survey.yaml")
        return 2
    try:
        bank = load_bank(argv[1])
    except (OSError, ValueError, yaml.YAMLError) as err:
        print(err)
        return 1
    print(f"{len(bank)} questions, all good.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
