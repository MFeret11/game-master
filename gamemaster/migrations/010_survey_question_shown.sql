-- Household Quarrel: the question stays off the TV until the judge has read it
-- out and presses "Show the question". 1 once they have.

ALTER TABLE survey_round ADD COLUMN question_shown INTEGER NOT NULL DEFAULT 0 CHECK (question_shown IN (0, 1));
