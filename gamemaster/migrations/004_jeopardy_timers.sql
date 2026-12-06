-- Clue timers: when the buzzers opened and when a team buzzed, in Unix seconds
-- (with fractions), so every screen counts down from the same moment.

ALTER TABLE jeopardy_game ADD COLUMN buzzers_opened_at REAL;
ALTER TABLE jeopardy_game ADD COLUMN buzzed_at REAL;
