-- Вторая версия БД расширяет базовую карточку. Уже внесённые изменения сохраняются.
BEGIN IMMEDIATE;

CREATE TABLE courses (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL
);
CREATE TABLE lessons (
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses(id),
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT ''
);
CREATE INDEX lessons_by_course ON lessons(course_id, id);
ALTER TABLE products ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE products ADD COLUMN course_id INTEGER REFERENCES courses(id);
ALTER TABLE orders ADD COLUMN product_id INTEGER REFERENCES products(id);

INSERT INTO courses (title) VALUES ('Эффективная педагогика');
INSERT INTO lessons (course_id, title, body)
SELECT id, 'Вводный модуль', 'Ознакомьтесь с планом курса и сформулируйте свою учебную задачу.'
FROM courses WHERE title = 'Эффективная педагогика';
INSERT INTO products (title, description, course_id)
SELECT title, 'Демонстрационный доступ к вводному модулю курса.', id FROM courses
WHERE title = 'Эффективная педагогика';
UPDATE orders SET product_id = (
    SELECT id FROM products WHERE course_id IS NOT NULL ORDER BY id LIMIT 1
) WHERE id IN (1, 2, 3) AND product_id IS NULL;

PRAGMA user_version = 2;
COMMIT;
