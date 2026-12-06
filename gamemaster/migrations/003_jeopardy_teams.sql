-- Jeopardy teams: two or more named teams in place of a fixed Left and Right.
-- Teams are numbered 1, 2, 3... within a game. Old games keep their names:
-- Left becomes team 1 and Right team 2.

CREATE TABLE jeopardy_team (
    id       INTEGER PRIMARY KEY,
    game_id  INTEGER NOT NULL REFERENCES jeopardy_game(id) ON DELETE CASCADE,
    team     INTEGER NOT NULL CHECK (team >= 1),
    name     TEXT NOT NULL,
    UNIQUE (game_id, team)
);

INSERT INTO jeopardy_team (game_id, team, name)
    SELECT id, 1, left_name FROM jeopardy_game;
INSERT INTO jeopardy_team (game_id, team, name)
    SELECT id, 2, right_name FROM jeopardy_game;

-- Which team buzzed in on the clue on screen.
ALTER TABLE jeopardy_game ADD COLUMN buzzed_team INTEGER;
UPDATE jeopardy_game SET buzzed_team = CASE buzzed_side WHEN 'left' THEN 1 WHEN 'right' THEN 2 END;
ALTER TABLE jeopardy_game DROP COLUMN buzzed_side;
ALTER TABLE jeopardy_game DROP COLUMN left_name;
ALTER TABLE jeopardy_game DROP COLUMN right_name;

-- Scores: rebuilt with a team number in place of the side (nothing points at this table).
CREATE TABLE jeopardy_score_new (
    id        INTEGER PRIMARY KEY,
    game_id   INTEGER NOT NULL REFERENCES jeopardy_game(id) ON DELETE CASCADE,
    team      INTEGER NOT NULL,
    delta     INTEGER NOT NULL,
    clue_id   INTEGER REFERENCES jeopardy_clue(id),   -- NULL for Final Jeopardy
    undone    INTEGER NOT NULL DEFAULT 0,
    at        TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO jeopardy_score_new (id, game_id, team, delta, clue_id, undone, at)
    SELECT id, game_id, CASE side WHEN 'left' THEN 1 ELSE 2 END, delta, clue_id, undone, at
    FROM jeopardy_score;
DROP TABLE jeopardy_score;
ALTER TABLE jeopardy_score_new RENAME TO jeopardy_score;

CREATE INDEX jeopardy_score_game ON jeopardy_score(game_id);
CREATE INDEX jeopardy_team_game ON jeopardy_team(game_id);
