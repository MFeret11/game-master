-- The shelf (gamemaster/shelf): who's here, the two teams, and what has been drawn and played.
-- One JSON document per party. Never a score: people keep that themselves.
CREATE TABLE shelf (
    party_id INTEGER PRIMARY KEY REFERENCES party(id),
    state    TEXT NOT NULL CHECK (json_valid(state))
);

-- The copies Undo goes back to, newest last.
CREATE TABLE shelf_undo (
    id       INTEGER PRIMARY KEY,
    party_id INTEGER NOT NULL REFERENCES party(id),
    label    TEXT NOT NULL,
    state    TEXT NOT NULL CHECK (json_valid(state))
);
CREATE INDEX shelf_undo_party ON shelf_undo (party_id, id);
