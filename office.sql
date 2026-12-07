BEGIN IMMEDIATE;
ALTER TABLE lessons ADD COLUMN is_stop INTEGER NOT NULL DEFAULT 0 CHECK(is_stop IN (0,1));
ALTER TABLE lessons ADD COLUMN module_position INTEGER;
ALTER TABLE lessons ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
CREATE TABLE office_records (
    id INTEGER PRIMARY KEY,
    section TEXT NOT NULL,
    owner_id INTEGER REFERENCES users(id),
    title TEXT NOT NULL,
    fields TEXT NOT NULL DEFAULT '{}',
    version INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER))
);
CREATE INDEX office_records_section ON office_records(section, id);
CREATE TABLE widget_blocks (
    id INTEGER PRIMARY KEY, widget_id INTEGER NOT NULL REFERENCES office_records(id),
    content TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE office_settings (section TEXT PRIMARY KEY, fields TEXT NOT NULL, version INTEGER NOT NULL);
CREATE TABLE office_operations (
    request_id TEXT PRIMARY KEY, signature TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE office_events (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL, record_id INTEGER REFERENCES office_records(id),
    subject TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', amount INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER))
);
CREATE INDEX office_events_record ON office_events(record_id, action, id);
CREATE TABLE lesson_permissions (
    user_id INTEGER NOT NULL REFERENCES users(id), lesson_id INTEGER NOT NULL REFERENCES lessons(id),
    manual INTEGER NOT NULL DEFAULT 0, skip_stop INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, lesson_id)
);
CREATE TABLE office_members (
    user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL, name TEXT NOT NULL,
    record_id INTEGER REFERENCES office_records(id), PRIMARY KEY(user_id, kind, name)
);
CREATE TABLE office_coupons (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    promo_id INTEGER NOT NULL REFERENCES office_records(id), code TEXT NOT NULL UNIQUE,
    used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1))
);
CREATE TABLE signup_confirmations (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE REFERENCES lesson_signups(email),
    confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1))
);
CREATE TABLE office_duplicates (
    duplicate_id INTEGER PRIMARY KEY REFERENCES users(id), main_id INTEGER NOT NULL REFERENCES users(id),
    merged INTEGER NOT NULL DEFAULT 0
);
INSERT INTO office_records(section,title,fields) VALUES
 ('forms','Тестовая анкета','{"question":"Что вы хотите изучить?","status":"Активна"}'),
 ('diplomas','Диплом об окончании курса','{"description":"За прохождение курса"}'),
 ('promos','Учебная скидка','{"percent":10,"limit":100}'),
 ('chats','Учебная группа','{"description":"Чат участников тестового курса"}'),
 ('processes','Проверить результаты','{"step":"Создать задачу","body":"Проверить результаты ученика"}'),
 ('partners','Тестовый партнёр','{"email":"partner@example.test"}'),
 ('mailing-list','Учебное уведомление','{"channel":"Email","body":"Тестовое сообщение","category":"Общие рассылки"}'),
 ('goals','Баллы за обучение','{"target":100}'),
 ('badges','Участник','{}'),
 ('test-list','Проверка знаний','{"question":"Сколько будет 2 + 2?","correct":"4"}'),
 ('crm-training','Как работать с задачами','{"body":"Откройте список задач, создайте задачу и переведите её в работу. После выполнения выберите статус Готова."}');
INSERT OR IGNORE INTO profile_fields(code,label,field_type) VALUES ('study_goal','Цель обучения','text');
PRAGMA user_version = 8;
COMMIT;
