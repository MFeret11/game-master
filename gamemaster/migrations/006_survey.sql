-- Survey Showdown (gamemaster/survey.py): two teams guess the top answers to a
-- survey question. Questions come from games/survey.yaml and are copied in when
-- a round starts, so a game in progress never depends on that file again.
--
-- A round's state (who controls it, strikes, which answers are up, who won the
-- points) is never stored: it's replayed from the round's moves, in order. So
-- undo is just deleting the last move, and scores are worked out from the
-- finished rounds.

CREATE TABLE survey_game (
    id              INTEGER PRIMARY KEY,
    party_id        INTEGER NOT NULL REFERENCES party(id),
    -- setup: naming teams; rounds: playing the board; bonus: the bonus round;
    -- done: winner on screen
    status          TEXT NOT NULL DEFAULT 'setup'
                    CHECK (status IN ('setup', 'rounds', 'bonus', 'done')),
    rounds          INTEGER NOT NULL DEFAULT 4,
    -- The bonus round: the team playing it and where it is.
    -- ready1, clock1, judge1: player 1 gets ready, answers against the clock, is scored
    -- ready2, clock2, judge2: the same for player 2; over: the total is in
    bonus_team      INTEGER,
    bonus_phase     TEXT CHECK (bonus_phase IN ('ready1', 'clock1', 'judge1', 'ready2', 'clock2', 'judge2', 'over')),
    bonus_clock_at  REAL,            -- Unix seconds the clock started
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE survey_team (
    id       INTEGER PRIMARY KEY,
    game_id  INTEGER NOT NULL REFERENCES survey_game(id) ON DELETE CASCADE,
    team     INTEGER NOT NULL CHECK (team >= 1),
    name     TEXT NOT NULL,
    UNIQUE (game_id, team)
);

-- One question on the board (kind 'main', numbered 1, 2, 3...) or one of the
-- bonus round's questions (kind 'bonus', numbered 1 to 5).
CREATE TABLE survey_round (
    id          INTEGER PRIMARY KEY,
    game_id     INTEGER NOT NULL REFERENCES survey_game(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('main', 'bonus')),
    number      INTEGER NOT NULL,
    multiplier  INTEGER NOT NULL DEFAULT 1,
    question    TEXT NOT NULL,
    UNIQUE (game_id, kind, number)
);

CREATE TABLE survey_answer (
    id        INTEGER PRIMARY KEY,
    round_id  INTEGER NOT NULL REFERENCES survey_round(id) ON DELETE CASCADE,
    rank      INTEGER NOT NULL,      -- 1 is the top answer
    text      TEXT NOT NULL,
    points    INTEGER NOT NULL,
    UNIQUE (round_id, rank)
);

-- Everything that happened in a round, in order:
--   buzz     a team rang in first on the face-off
--   reveal   an answer went up (rank)
--   strike   a wrong guess
--   control  the team that plays the board (after the face-off)
--   pick     bonus round: what player 1 or 2 said matched this answer (rank),
--            or nothing on the board (rank NULL)
CREATE TABLE survey_move (
    id        INTEGER PRIMARY KEY,
    round_id  INTEGER NOT NULL REFERENCES survey_round(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('buzz', 'reveal', 'strike', 'control', 'pick')),
    team      INTEGER,
    rank      INTEGER,
    player    INTEGER CHECK (player IN (1, 2)),
    at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX survey_game_party ON survey_game(party_id);
CREATE INDEX survey_round_game ON survey_round(game_id);
CREATE INDEX survey_move_round ON survey_move(round_id);
