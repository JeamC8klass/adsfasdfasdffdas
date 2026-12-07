-- Локальная модель одного учебного кабинета и вымышленные данные для демонстрации.
-- Интерфейс карточки определяет поля профиля; схему хранения выбирает локальное приложение.
-- Заказы, покупки и членство хранятся отдельно. См. https://getcourse.ru/blog/275882
-- Временные метки представлены секундами UTC.
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT 'Не указан',
    birth_date TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    auto_name INTEGER NOT NULL DEFAULT 1 CHECK (auto_name IN (0, 1)),
    subscribe_status TEXT NOT NULL DEFAULT 'Все сообщения',
    sms_disabled INTEGER NOT NULL DEFAULT 0 CHECK (sms_disabled IN (0, 1)),
    main_transport TEXT NOT NULL DEFAULT 'Автоматический выбор',
    manager TEXT NOT NULL DEFAULT '',
    facebook TEXT NOT NULL DEFAULT '',
    vk TEXT NOT NULL DEFAULT '',
    yandex_id TEXT NOT NULL DEFAULT '',
    mail_general INTEGER NOT NULL DEFAULT 1 CHECK (mail_general IN (0, 1)),
    registered_at INTEGER,
    last_active_at INTEGER
);

CREATE TABLE user_groups (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE group_memberships (
    user_id INTEGER NOT NULL REFERENCES users(id),
    group_id INTEGER NOT NULL REFERENCES user_groups(id),
    PRIMARY KEY (user_id, group_id)
);

-- Дополнительные поля определяет сама школа. Код сохраняется при переименовании.
CREATE TABLE profile_fields (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    field_type TEXT NOT NULL
);

CREATE TABLE profile_field_values (
    user_id INTEGER NOT NULL REFERENCES users(id),
    field_id INTEGER NOT NULL REFERENCES profile_fields(id),
    value_text TEXT NOT NULL,
    PRIMARY KEY (user_id, field_id)
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL,
    number TEXT NOT NULL UNIQUE,
    total_minor INTEGER NOT NULL DEFAULT 0 CHECK (total_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'RUB',
    created_at INTEGER NOT NULL
);

CREATE TABLE purchases (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    starts_at INTEGER NOT NULL,
    ends_at INTEGER,
    is_frozen INTEGER NOT NULL DEFAULT 0 CHECK (is_frozen IN (0, 1)),
    is_cancelled INTEGER NOT NULL DEFAULT 0 CHECK (is_cancelled IN (0, 1)),
    training_access_disabled INTEGER NOT NULL DEFAULT 0 CHECK (training_access_disabled IN (0, 1)),
    CHECK (ends_at IS NULL OR ends_at >= starts_at)
);

-- Одна запись покупки может быть связана с несколькими заказами, например при продлении.
CREATE TABLE purchase_orders (
    purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    order_id INTEGER NOT NULL REFERENCES orders(id),
    PRIMARY KEY (purchase_id, order_id)
);

CREATE INDEX orders_by_user ON orders(user_id);
CREATE INDEX purchases_by_user ON purchases(user_id);
CREATE INDEX purchase_orders_by_order ON purchase_orders(order_id);

-- Здесь только доступ по покупке. Права, предоставленные другими способами,
-- должны учитываться отдельно при проверке доступа к конкретному тренингу.
-- Отключение одной покупки не меняет заказ, группы или другие покупки.
CREATE VIEW active_training_purchases AS
SELECT id AS purchase_id, user_id, product_id
FROM purchases
WHERE training_access_disabled = 0
  AND is_cancelled = 0
  AND is_frozen = 0
  AND starts_at <= CAST(strftime('%s', 'now') AS INTEGER)
  AND (ends_at IS NULL OR ends_at > CAST(strftime('%s', 'now') AS INTEGER));

CREATE TABLE profile_history (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    occurred_at INTEGER NOT NULL DEFAULT (CAST(strftime('%s','now') AS INTEGER)),
    kind TEXT NOT NULL,
    text TEXT NOT NULL
);

CREATE INDEX profile_history_by_user ON profile_history(user_id, occurred_at, id);

INSERT INTO users (id, display_name, email, country, subscribe_status, registered_at, last_active_at)
VALUES (1, 'a.petrov', 'a.petrov@example.test', 'Россия', 'Ничего из этого',
    strftime('%s','2024-10-11 12:00:00'), strftime('%s','2026-11-30 09:00:00'));
INSERT INTO user_groups (id, name) VALUES
    (1, 'Демонстрационная группа'), (2, 'Группа 2'), (3, 'Группа 3');

INSERT INTO orders (id, user_id, status, number, created_at) VALUES
    (1, 1, 'Новый', '0001', strftime('%s','2026-02-18 10:54:15')),
    (2, 1, 'Новый', '0002', strftime('%s','2026-02-18 10:55:00')),
    (3, 1, 'Новый', '0003', strftime('%s','2026-02-18 11:03:00'));

INSERT INTO profile_history (user_id, occurred_at, kind, text)
SELECT user_id, created_at, 'order', 'Заявка #' || number || ' — 0 руб.' FROM orders;

INSERT INTO profile_history (user_id, occurred_at, kind, text) VALUES
    (1, strftime('%s','2024-10-11 12:00:00'), 'registration', 'Пользователь зарегистрирован. Приглашён администратором'),
    (1, strftime('%s','2026-02-18 10:51:00'), 'group', 'Пользователь добавлен в группу Группа 2'),
    (1, strftime('%s','2026-02-18 10:52:00'), 'group', 'Пользователь удалён из группы Группа 2'),
    (1, strftime('%s','2026-02-18 10:53:00'), 'group', 'Пользователь добавлен в группу Группа 3'),
    (1, strftime('%s','2026-02-18 10:54:00'), 'group', 'Пользователь удалён из группы Группа 3'),
    (1, strftime('%s','2026-02-18 10:59:00'), 'group', 'Пользователь добавлен в группу Демонстрационная группа'),
    (1, strftime('%s','2026-02-18 11:02:00'), 'group', 'Пользователь удалён из группы Демонстрационная группа');

PRAGMA user_version = 1;
COMMIT;
