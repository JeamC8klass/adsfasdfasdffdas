BEGIN IMMEDIATE;
CREATE TABLE local_accounts (
    id INTEGER PRIMARY KEY, login TEXT NOT NULL COLLATE NOCASE UNIQUE,
    role TEXT NOT NULL CHECK(role IN ('admin','manager','student')),
    user_id INTEGER REFERENCES users(id), salt BLOB NOT NULL, password_hash BLOB NOT NULL,
    CHECK ((role='student')=(user_id IS NOT NULL))
);
CREATE UNIQUE INDEX account_student ON local_accounts(user_id) WHERE user_id IS NOT NULL;
CREATE TABLE local_sessions (digest BLOB PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES local_accounts(id), expires INTEGER NOT NULL);
CREATE INDEX session_expiry ON local_sessions(expires);
CREATE TABLE process_designs (
    process_id INTEGER PRIMARY KEY REFERENCES office_records(id), version INTEGER NOT NULL,
    trigger TEXT NOT NULL, published INTEGER NOT NULL, graph TEXT NOT NULL
);
CREATE TABLE process_runs (
    id INTEGER PRIMARY KEY, process_id INTEGER NOT NULL REFERENCES office_records(id),
    user_id INTEGER NOT NULL REFERENCES users(id), source TEXT NOT NULL, event_key TEXT NOT NULL,
    version INTEGER NOT NULL, graph TEXT NOT NULL, object_id INTEGER NOT NULL, cursor TEXT, status TEXT NOT NULL,
    due INTEGER, created INTEGER NOT NULL, error TEXT NOT NULL DEFAULT '',
    UNIQUE(process_id,user_id,event_key)
);
CREATE INDEX process_due ON process_runs(status,due);
CREATE TABLE process_steps (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES process_runs(id),
    node TEXT NOT NULL, result TEXT NOT NULL, occurred INTEGER NOT NULL
);
INSERT INTO office_records(section,title,fields) VALUES ('processes','Проверка ответа ученика','{"step":"Создать задачу","body":"Проверить ответ ученика"}');
INSERT INTO process_designs(process_id,version,trigger,published,graph) VALUES(last_insert_rowid(),1,'answer',0,
    '{"object":"user","start":"n1","nodes":[{"id":"n1","type":"task","value":"Проверить ответ ученика","next":"n2"},{"id":"n2","type":"message","value":"Ваш ответ передан на проверку.","next":"n3"},{"id":"n3","type":"end"}]}');
PRAGMA user_version=9;
COMMIT;
