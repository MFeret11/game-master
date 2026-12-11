-- The trivia game is now "Peril!" (definitely not a famous quiz show).
-- Renames its tables, the Double Trouble flag and the indexes; scores carry over.
-- Renaming a table also updates the other tables' references to it.

ALTER TABLE jeopardy_category RENAME TO peril_category;
ALTER TABLE jeopardy_clue RENAME TO peril_clue;
ALTER TABLE jeopardy_game RENAME TO peril_game;
ALTER TABLE jeopardy_team RENAME TO peril_team;
ALTER TABLE jeopardy_score RENAME TO peril_score;
ALTER TABLE peril_clue RENAME COLUMN daily_double TO double_trouble;
DROP INDEX jeopardy_score_game;
DROP INDEX jeopardy_team_game;
DROP INDEX jeopardy_game_party;
CREATE INDEX peril_score_game ON peril_score(game_id);
CREATE INDEX peril_team_game ON peril_team(game_id);
CREATE INDEX peril_game_party ON peril_game(party_id);
