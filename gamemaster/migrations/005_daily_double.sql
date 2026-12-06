-- rebuilds tables
-- Daily Double: a new 'wager' step for the clue on screen (the team that plays
-- it and its wager are chosen before the clue shows), and a flag on each clue.
-- The CHECK on clue_phase can only change by rebuilding jeopardy_game.

CREATE TABLE jeopardy_game_new (
    id                 INTEGER PRIMARY KEY,
    party_id           INTEGER NOT NULL REFERENCES party(id),
    -- setup: picking categories and teams; board: playing clues;
    -- final: Final Jeopardy; done: winner on screen
    status             TEXT NOT NULL DEFAULT 'setup'
                       CHECK (status IN ('setup', 'board', 'final', 'done')),
    difficulty         TEXT NOT NULL DEFAULT 'mixed'
                       CHECK (difficulty IN ('easier', 'mixed', 'harder')),
    -- The clue on screen, if any, and where it is:
    -- wager (Daily Double: choosing the team and wager, clue still hidden),
    -- open (buzzers live), buzzed (a team is answering), revealed (response shown)
    clue_id            INTEGER REFERENCES jeopardy_clue(id),
    clue_phase         TEXT CHECK (clue_phase IN ('wager', 'open', 'buzzed', 'revealed')),
    buzzed_team        INTEGER,       -- for a Daily Double: the team playing it
    buzzers_opened_at  REAL,          -- Unix seconds
    buzzed_at          REAL,
    dd_wager           INTEGER,       -- the Daily Double wager, while that clue is on screen
    -- Final Jeopardy: category (wagers on paper), clue (timer running), revealed
    final_key          TEXT,
    final_category     TEXT,
    final_text         TEXT,
    final_response     TEXT,
    final_phase        TEXT CHECK (final_phase IN ('category', 'clue', 'revealed')),
    final_clue_at      TEXT,
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO jeopardy_game_new (id, party_id, status, difficulty, clue_id, clue_phase, buzzed_team,
                               buzzers_opened_at, buzzed_at, final_key, final_category, final_text,
                               final_response, final_phase, final_clue_at, created_at)
    SELECT id, party_id, status, difficulty, clue_id, clue_phase, buzzed_team,
           buzzers_opened_at, buzzed_at, final_key, final_category, final_text,
           final_response, final_phase, final_clue_at, created_at
    FROM jeopardy_game;
DROP TABLE jeopardy_game;
ALTER TABLE jeopardy_game_new RENAME TO jeopardy_game;
CREATE INDEX jeopardy_game_party ON jeopardy_game(party_id);

ALTER TABLE jeopardy_clue ADD COLUMN daily_double INTEGER NOT NULL DEFAULT 0;
