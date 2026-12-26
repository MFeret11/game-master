-- The judge can fix a score by hand ("that one two clues ago was right after all"),
-- in both games.

-- Peril: a score row that's a fix, not a clue or a Final Peril wager.
ALTER TABLE peril_score ADD COLUMN fix INTEGER NOT NULL DEFAULT 0 CHECK (fix IN (0, 1));

-- Household Quarrel works its scores out from the rounds; fixes are added on top.
CREATE TABLE survey_fix (
    id       INTEGER PRIMARY KEY,
    game_id  INTEGER NOT NULL REFERENCES survey_game(id) ON DELETE CASCADE,
    team     INTEGER NOT NULL,
    delta    INTEGER NOT NULL,
    at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX survey_fix_game ON survey_fix(game_id);
