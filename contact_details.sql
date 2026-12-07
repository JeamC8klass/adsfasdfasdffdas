BEGIN IMMEDIATE;
CREATE TABLE contacts_new (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('Звонок', 'Встреча', 'Скайп')),
    summary TEXT NOT NULL,
    manager TEXT NOT NULL,
    phone TEXT NOT NULL,
    occurred_at INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    transcript TEXT NOT NULL DEFAULT '',
    finish_status TEXT NOT NULL DEFAULT 'Еще не завершено',
    direction TEXT NOT NULL DEFAULT '',
    failed_reason TEXT NOT NULL DEFAULT '',
    UNIQUE(user_id, request_id)
);
INSERT INTO contacts_new(id, user_id, kind, summary, manager, phone, occurred_at, request_id)
SELECT id, user_id, kind, summary, manager, phone, occurred_at, request_id FROM contacts;
DROP TABLE contacts;
ALTER TABLE contacts_new RENAME TO contacts;
CREATE INDEX contacts_by_user ON contacts(user_id, occurred_at, id);
PRAGMA user_version = 7;
COMMIT;
