BEGIN IMMEDIATE;
CREATE TABLE certification_slots (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity >= 0)
);
CREATE TABLE certification_signups (
    slot_id INTEGER NOT NULL REFERENCES certification_slots(id),
    email TEXT NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER)),
    PRIMARY KEY (slot_id, email)
);
CREATE TABLE lesson_signups (
    email TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER))
);
INSERT INTO certification_slots(id, label, capacity) VALUES
    (1, '20.04.26', 5), (2, '22.04.26', 8), (3, '24.04.26', 9);
PRAGMA user_version = 5;
COMMIT;
