BEGIN IMMEDIATE;
CREATE TABLE contacts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('Звонок', 'Встреча')),
    summary TEXT NOT NULL,
    manager TEXT NOT NULL,
    phone TEXT NOT NULL,
    occurred_at INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    UNIQUE(user_id, request_id)
);
CREATE INDEX contacts_by_user ON contacts(user_id, occurred_at, id);
PRAGMA user_version = 6;
COMMIT;
