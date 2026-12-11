-- Survey Showdown bonus round: the judge records each answer on the judge's card
-- while the clock runs, and the TV reveals them one at a time afterwards.
-- bonus_shown counts how many of the current player's answers are revealed.

ALTER TABLE survey_game ADD COLUMN bonus_shown INTEGER NOT NULL DEFAULT 0;
