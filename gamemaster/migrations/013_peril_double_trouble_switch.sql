-- Peril: the judge can play without Double Troubles (setup screen). The next game starts the same way.

ALTER TABLE peril_game ADD COLUMN double_troubles INTEGER NOT NULL DEFAULT 1 CHECK (double_troubles IN (0, 1));
