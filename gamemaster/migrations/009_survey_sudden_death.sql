-- rebuilds tables
-- Household Quarrel: the bonus round is gone, and a tie after the last round
-- goes to a sudden-death round (survey_round.sudden_death). The bonus round's
-- columns and values come out of the CHECKs, which means rebuilding
-- survey_game, survey_round and survey_move. Finished bonus rounds are
-- deleted; a game left in the bonus round goes back to its final scores.

DELETE FROM survey_move WHERE kind = 'pick' OR round_id IN (SELECT id FROM survey_round WHERE kind = 'bonus');
DELETE FROM survey_answer WHERE round_id IN (SELECT id FROM survey_round WHERE kind = 'bonus');
DELETE FROM survey_round WHERE kind = 'bonus';

CREATE TABLE survey_game_new (
    id          INTEGER PRIMARY KEY,
    party_id    INTEGER NOT NULL REFERENCES party(id),
    -- setup: naming teams; rounds: playing the board; done: winner on screen
    status      TEXT NOT NULL DEFAULT 'setup'
                CHECK (status IN ('setup', 'rounds', 'done')),
    rounds      INTEGER NOT NULL DEFAULT 4,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO survey_game_new (id, party_id, status, rounds, created_at)
    SELECT id, party_id, CASE status WHEN 'bonus' THEN 'done' ELSE status END, rounds, created_at FROM survey_game;
DROP TABLE survey_game;
ALTER TABLE survey_game_new RENAME TO survey_game;
CREATE INDEX survey_game_party ON survey_game(party_id);

-- One question on the board, numbered 1, 2, 3... A sudden-death round comes
-- after the last one when the scores are tied: a face-off where only the top
-- answer counts.
CREATE TABLE survey_round_new (
    id            INTEGER PRIMARY KEY,
    game_id       INTEGER NOT NULL REFERENCES survey_game(id) ON DELETE CASCADE,
    number        INTEGER NOT NULL,
    multiplier    INTEGER NOT NULL DEFAULT 1,
    question      TEXT NOT NULL,
    sudden_death  INTEGER NOT NULL DEFAULT 0 CHECK (sudden_death IN (0, 1)),
    UNIQUE (game_id, number)
);
INSERT INTO survey_round_new (id, game_id, number, multiplier, question)
    SELECT id, game_id, number, multiplier, question FROM survey_round;
DROP TABLE survey_round;
ALTER TABLE survey_round_new RENAME TO survey_round;
CREATE INDEX survey_round_game ON survey_round(game_id);

-- Everything that happened in a round, in order:
--   buzz     a team rang in first on the face-off
--   reveal   an answer went up (rank)
--   strike   a wrong guess
--   control  the team that plays the board (the face-off winner's play or pass)
CREATE TABLE survey_move_new (
    id        INTEGER PRIMARY KEY,
    round_id  INTEGER NOT NULL REFERENCES survey_round(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('buzz', 'reveal', 'strike', 'control')),
    team      INTEGER,
    rank      INTEGER,
    at        TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO survey_move_new (id, round_id, kind, team, rank, at)
    SELECT id, round_id, kind, team, rank, at FROM survey_move;
DROP TABLE survey_move;
ALTER TABLE survey_move_new RENAME TO survey_move;
CREATE INDEX survey_move_round ON survey_move(round_id);
