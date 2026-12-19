"""Turn ProtoQA's survey data into Household Quarrel candidate questions.

ProtoQA (https://github.com/iesl/protoqa-data, CC BY 4.0) has two kinds of
survey question:

  scraped        about 9,800 questions from the TV show's real surveys, taken
                 from fan sites (data/train/train.jsonl, data/dev/dev.scraped.jsonl).
                 The content is the show's, so keep it in data/ (never committed).
  crowdsourced   51 questions the researchers put to about 100 people each
                 (data/dev/dev.crowdsourced.jsonl). Their answers come in
                 unnamed groups, so they're printed for a person to label.

This script only filters and tidies; it doesn't choose. It keeps questions with
MIN_ANSWERS to MAX_ANSWERS answers that fit the game's rules, drops repeats and
anything matching DATED or CRUDE, fixes the show's Title Case and missing
apostrophes, and writes the rest as numbered candidates. Pick the good ones
into data/survey.yaml by hand (played alongside games/survey.yaml) (fix any proper nouns the tidy-up lowercased),
then check it:

    python tools/import_protoqa.py train.jsonl dev.scraped.jsonl --out data/protoqa-candidates.yaml
    python tools/import_protoqa.py dev.crowdsourced.jsonl --out data/protoqa-polled.yaml
    uv run python -m gamemaster.survey check data/survey.yaml

The data has no dates (it was collected in 2019-2020), so "too old" can only
be judged by what a question mentions: that's what DATED is for.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gamemaster.survey import MAX_ANSWERS, MIN_ANSWERS  # noqa: E402

MAX_QUESTION_LENGTH = 130      # longer ones are hard to read off a TV
MIN_TOP_ANSWER = 15            # a #1 answer below this makes a flat, guessy board

# Words that date a question or an answer (old tech, old shows, old money).
DATED = re.compile(r"\b(" + "|".join([
    r"vcr", r"vhs", r"cassette", r"walkman", r"pager", r"beeper", r"fax", r"phone ?book",
    r"yellow pages", r"answering machine", r"rolodex", r"floppy", r"cd player", r"dvd",
    r"blockbuster", r"film camera", r"rotary", r"pay ?phone", r"phone booth", r"typewriter",
    r"encyclopedia", r"myspace", r"aol", r"blackberry", r"ipod", r"palm pilot", r"dial.?up",
    r"rabbit ears", r"antenna", r"camcorder", r"polaroid", r"tape deck", r"8.?track",
    r"jay leno", r"oprah", r"letterman", r"seinfeld", r"friends\b.*tv", r"flintstone",
    r"jetsons", r"bill clinton", r"monica", r"george bush", r"obama", r"trump", r"britney",
    r"paris hilton", r"tiger woods", r"michael jackson", r"elvis", r"madonna", r"o\.?j\.?",
    r"saddam", r"y2k", r"tamagotchi", r"pokemon cards", r"beanie bab",
]) + r")\b", re.IGNORECASE)

# Words that make a question too crude or mean for the room.
CRUDE = re.compile(r"\b(" + "|".join([
    r"sex\w*", r"naked", r"nude", r"strip\w*", r"breasts?", r"boobs?", r"penis", r"virgin\w*",
    r"condom", r"viagra", r"porn\w*", r"hooker", r"prostitut\w*", r"butt", r"booty",
    r"fat", r"ugly", r"midget", r"retard\w*", r"bra\b", r"underwear", r"thong", r"panties",
    r"bedroom", r"in bed", r"lover", r"affair", r"cheat\w*", r"mistress", r"erotic",
    r"orgasm", r"kinky", r"horny", r"genital\w*", r"crotch", r"wife.*shouldn'?t", r"man'?s job",
    r"woman'?s job", r"housewife",
]) + r")\b", re.IGNORECASE)

# Missing apostrophes the fan sites left out.
APOSTROPHES = {
    "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "wouldnt": "wouldn't",
    "couldnt": "couldn't", "shouldnt": "shouldn't", "cant": "can't", "wont": "won't",
    "isnt": "isn't", "arent": "aren't", "wasnt": "wasn't", "werent": "weren't",
    "youre": "you're", "youd": "you'd", "youve": "you've", "youll": "you'll",
    "theyre": "they're", "thats": "that's", "whats": "what's", "im": "I'm", "ive": "I've",
    "id": "I'd", "hes": "he's", "shes": "she's", "theres": "there's", "lets": "let's",
}

# Words that stay capitalised in a sentence-cased question.
KEEP_CAPS = {"tv", "us", "u.s.", "usa", "dvd", "atm", "pc", "id", "ok", "nfl", "nba"}
DAYS_AND_MONTHS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "christmas", "thanksgiving",
    "halloween", "easter", "valentine's", "american", "americans", "god", "santa",
}


def tidy_text(text: str) -> str:
    """Straight apostrophes, single spaces, and the missing apostrophes put back."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+", " ", text).strip()

    def fix(match: re.Match) -> str:
        word = match.group(0)
        fixed = APOSTROPHES.get(word.lower())
        if not fixed:
            return word
        return fixed if word.islower() or fixed.startswith("I") else fixed.capitalize()

    return re.sub(r"[A-Za-z]+", fix, text)


def sentence_case(question: str) -> str:
    """The fan sites Title Case Every Word; the board reads better as a sentence."""
    words = question.split(" ")
    capitalised = sum(1 for w in words if w[:1].isupper())
    if capitalised < len(words) / 2:            # already a sentence
        return question[0].upper() + question[1:]
    out = []
    for n, word in enumerate(words):
        bare = word.lower().strip(",.?!:;\"()")
        if n == 0:
            out.append(word[0].upper() + word[1:].lower())
        elif bare in KEEP_CAPS:
            out.append(word.upper())
        elif bare in DAYS_AND_MONTHS:
            out.append(word[0].upper() + word[1:].lower())
        else:
            out.append(word.lower())
    return " ".join(out)


def tidy_question(text: str) -> str:
    question = sentence_case(tidy_text(text))
    question = re.sub(r"\bi\b", "I", question)
    if not question.endswith((".", "?", "!")):
        question += "."
    return question


def tidy_answer(text: str) -> str:
    answer = tidy_text(text)
    answer = re.sub(r"\s*/\s*", " / ", answer)
    answer = " ".join(w.upper() if w.lower() in KEEP_CAPS else w for w in answer.split(" "))
    return answer[:1].upper() + answer[1:]


def board(raw: dict[str, int]) -> dict[str, int] | None:
    """The answers as a board (most points first), or None if they don't fit the game."""
    answers: dict[str, int] = {}
    for text, points in sorted(raw.items(), key=lambda kv: -kv[1]):
        answer = tidy_answer(text)
        if answer.casefold() in {a.casefold() for a in answers}:
            return None                        # two answers tidy to the same thing
        answers[answer] = int(points)
    points = list(answers.values())
    if not MIN_ANSWERS <= len(points) <= MAX_ANSWERS:
        return None
    if min(points) < 1 or sum(points) > 100 or points[0] < MIN_TOP_ANSWER:
        return None
    return answers


def scraped(records: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """Filtered, tidied candidates from the scraped questions, and why the rest went."""
    dropped = {"answers don't fit": 0, "too long": 0, "dated": 0, "crude": 0, "repeat": 0}
    seen: set[str] = set()
    out = []
    for record in records:
        original = record["question"]["original"]
        raw = record["answers"]["raw"]
        everything = original + " " + " ".join(raw)
        answers = board(raw)
        question = tidy_question(original)
        key = re.sub(r"[^a-z ]", "", question.lower())
        if answers is None:
            dropped["answers don't fit"] += 1
        elif len(question) > MAX_QUESTION_LENGTH:
            dropped["too long"] += 1
        elif CRUDE.search(everything):
            dropped["crude"] += 1
        elif DATED.search(everything):
            dropped["dated"] += 1
        elif key in seen:
            dropped["repeat"] += 1
        else:
            seen.add(key)
            out.append({"id": record["metadata"]["id"], "question": question, "answers": answers})
    return out, dropped


def crowdsourced(records: list[dict]) -> list[dict]:
    """The polled questions, each answer group with its biggest strings, for labelling."""
    out = []
    for record in records:
        clusters = sorted(record["answers"]["clusters"].values(), key=lambda c: -c["count"])
        raw = record["answers"]["raw"]
        groups = []
        for cluster in clusters:
            strings = sorted(cluster["answers"], key=lambda s: -raw.get(s, 0))
            groups.append({"count": cluster["count"], "said": strings[:6]})
        out.append({
            "id": record["metadata"]["id"],
            "question": tidy_question(record["question"]["original"]),
            "people": record["num"]["answers"],
            "groups": groups,
        })
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+", type=Path, help="ProtoQA .jsonl files")
    parser.add_argument("--out", type=Path, required=True, help="where to write the candidates")
    args = parser.parse_args(argv)

    records = [json.loads(line) for path in args.files for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    polled = [r for r in records if r["metadata"].get("source") == "umass-crowdsource"]
    shows = [r for r in records if r["metadata"].get("source") != "umass-crowdsource"]

    result: list[dict] = []
    if shows:
        kept, dropped = scraped(shows)
        result += kept
        print(f"{len(shows)} scraped questions: kept {len(kept)}; dropped " +
              ", ".join(f"{n} {why}" for why, n in dropped.items()))
    if polled:
        result += crowdsourced(polled)
        print(f"{len(polled)} polled questions written for labelling")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(yaml.safe_dump(result, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
