-- Peril: the team the judge said picks the next square (who goes first, or a change).
-- A team that gets a clue right after that takes over; picker_since is the last score
-- there was when the judge said it, so undo needs nothing special.

ALTER TABLE peril_game ADD COLUMN picker INTEGER;
ALTER TABLE peril_game ADD COLUMN picker_since INTEGER NOT NULL DEFAULT 0;
