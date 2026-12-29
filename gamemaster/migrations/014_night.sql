-- The party night (SPEC §5): teams, rounds, challenges, scores.
--
-- The whole night is one JSON document. Every action saves a new copy, so Undo goes
-- back to the copy before, and a restart picks up from the last one. Scores are never
-- in it: they're counted from its results (night.scores).
CREATE TABLE night (
    id         INTEGER PRIMARY KEY,
    party_id   INTEGER NOT NULL REFERENCES party(id),
    state      TEXT NOT NULL CHECK (json_valid(state)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX night_party ON night (party_id, id);

-- The copies Undo goes back to, newest last (night.UNDO_MAX of them).
CREATE TABLE night_undo (
    id       INTEGER PRIMARY KEY,
    night_id INTEGER NOT NULL REFERENCES night(id) ON DELETE CASCADE,
    label    TEXT NOT NULL,
    state    TEXT NOT NULL CHECK (json_valid(state))
);
CREATE INDEX night_undo_night ON night_undo (night_id, id);

-- Tables from the October 2026 plan that nothing ever wrote to, and the games list,
-- which now lives in its YAML file (night/games_list.py). person, player and team stay: the
-- log points at them.
DROP TABLE vote;
DROP TABLE report;
DROP TABLE pick;
DROP TABLE result;
DROP TABLE match_player;
DROP TABLE match_side;
DROP TABLE match;
DROP TABLE challenge_target;
DROP TABLE challenge;
DROP TABLE hat;
DROP TABLE round;
DROP TABLE draft_pick;
DROP TABLE game_version;
DROP TABLE game_tag;
DROP TABLE game_format;
DROP TABLE game;
