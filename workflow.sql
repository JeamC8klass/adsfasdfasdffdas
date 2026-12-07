BEGIN IMMEDIATE;
CREATE TABLE crm_tasks (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL, details TEXT NOT NULL DEFAULT '', deadline TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'В очереди' CHECK (status IN ('В очереди', 'В работе', 'Готова')),
    created_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER)),
    request_id TEXT, UNIQUE (user_id, request_id)
);
CREATE TABLE email_drafts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    recipient TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    updated_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER)),
    request_id TEXT, UNIQUE (user_id, request_id)
);
CREATE INDEX tasks_by_user ON crm_tasks(user_id, id);
CREATE INDEX drafts_by_user ON email_drafts(user_id, updated_at, id);

INSERT INTO crm_tasks(user_id, title, details) VALUES
    (1, 'Проверить доступ к учебному курсу', 'Демонстрационная задача. Откройте карточку и проверьте список доступных тренингов.');
INSERT INTO email_drafts(user_id, recipient, subject, body)
SELECT id, email, 'Пример письма', 'Здравствуйте! Здесь можно подготовить текст письма для участника.'
FROM users WHERE id = 1;
PRAGMA user_version = 4;
COMMIT;
