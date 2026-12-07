"""Local catalog, order transitions and product access."""
import json
import re
import time


class RequestError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status = status
        self.details = details or {}


def add_modules_schema(db, root, first_run):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA user_version").fetchone()[0] != 2:
            return
        db.execute("""
            CREATE TABLE course_modules (
                course_id INTEGER NOT NULL REFERENCES courses(id),
                position INTEGER NOT NULL, title TEXT NOT NULL,
                PRIMARY KEY (course_id, position)
            )
        """)
        db.execute("ALTER TABLE courses ADD COLUMN catalog_position INTEGER")
        db.execute("""
            UPDATE lessons SET title = 'Пример локального урока'
            WHERE id = 1 AND course_id = 1 AND title = 'Вводный модуль'
              AND body = 'Ознакомьтесь с планом курса и сформулируйте свою учебную задачу.'
        """)
        source = root / "courses_seed.json"
        if first_run and source.is_file():
            entries = json.loads(source.read_text(encoding="utf-8"))
            seed_courses(db, entries)
        db.execute("PRAGMA user_version = 3")


def seed_courses(db, entries):
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("Неверный формат списка курсов.")
    for item in entries:
        if (not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip()
                or not isinstance(item.get("modules"), list)
                or not all(isinstance(title, str) and title.strip() for title in item["modules"])):
            raise RuntimeError("Неверный формат записи курса.")
    first_course = db.execute("SELECT id, title FROM courses ORDER BY id LIMIT 1").fetchone()
    selected = next((i for i, item in enumerate(entries)
                     if item["title"] == first_course["title"]), 0)
    for position, item in enumerate(entries):
        if position == selected:
            course_id = first_course["id"]
            db.execute("UPDATE courses SET title = ?, catalog_position = ? WHERE id = ?",
                       (item["title"], position, course_id))
            db.execute("UPDATE products SET title = ? WHERE title = ? AND course_id = ?",
                       (item["title"], first_course["title"], course_id))
        else:
            created = db.execute("INSERT INTO courses (title, catalog_position) VALUES (?, ?)",
                                 (item["title"], position))
            course_id = created.lastrowid
        db.executemany("INSERT INTO course_modules(course_id, position, title) VALUES (?, ?, ?)",
                       [(course_id, i, title) for i, title in enumerate(item["modules"])])


def enrolled_courses(db, user_id):
    rows = db.execute("""
        SELECT DISTINCT c.id, c.title FROM active_training_purchases access
        JOIN products p ON p.id = access.product_id JOIN courses c ON c.id = p.course_id
        WHERE access.user_id = ?
        UNION SELECT c.id,c.title FROM courses c JOIN lessons l ON l.course_id=c.id
        JOIN lesson_permissions lp ON lp.lesson_id=l.id WHERE lp.user_id=? AND lp.manual=1
        ORDER BY 2,1
    """, (user_id,user_id))
    return [dict(row) for row in rows]


def purchase_list(db, user_id):
    rows = db.execute("""
        SELECT p.id, p.user_id, p.product_id, pr.title, pr.course_id,
               p.starts_at, p.ends_at, p.is_cancelled,
               (active.purchase_id IS NOT NULL) AS active
        FROM purchases p JOIN products pr ON pr.id = p.product_id
        LEFT JOIN active_training_purchases active ON active.purchase_id = p.id
        WHERE p.user_id = ? ORDER BY p.id DESC
    """, (user_id,))
    return [dict(row, active=bool(row["active"]), is_cancelled=bool(row["is_cancelled"])) for row in rows]


def course_lessons(db,user_id,course_id=None):
    query="""SELECT l.id, course_id, title, body, l.is_stop,l.module_position,l.version, coalesce(p.manual,0) AS manual,
            coalesce(p.skip_stop,0) AS skip_stop, EXISTS(
              SELECT 1 FROM office_records a WHERE a.section='answers' AND json_extract(a.fields,'$.lesson')=l.id
              AND (SELECT e.action FROM office_events e WHERE e.record_id=a.id AND e.user_id=?
                   AND e.action IN ('accept-answer','return-answer') ORDER BY e.id DESC LIMIT 1)='accept-answer'
            ) AS passed FROM lessons l LEFT JOIN lesson_permissions p
            ON p.lesson_id=l.id AND p.user_id=?"""
    args = [user_id,user_id]
    if course_id is not None:
        query += " WHERE l.course_id=?"
        args.append(course_id)
    return db.execute(query+" ORDER BY l.id",args)


def student_courses(db,uid):
    bought={p["course_id"] for p in purchase_list(db,uid) if p["active"]}
    courses=enrolled_courses(db,uid)
    for course in courses:
        lessons=[]
        locked=False
        for item in course_lessons(db,uid,course["id"]):
            if course["id"] in bought or item["manual"]:
                available=bool(item["manual"] or not locked)
                lessons.append({"id":item["id"],"title":item["title"],"available":available,
                                "body":item["body"] if available else "", "passed":bool(item["passed"])})
            if item["is_stop"] and not item["passed"] and not item["skip_stop"]:
                locked=True
        course["lessons"]=lessons
    return courses


def load_catalog(db, user_id):
    courses = {row["id"]: dict(row, lessons=[], modules=[]) for row in db.execute("""
        SELECT id, title FROM courses ORDER BY catalog_position IS NULL, catalog_position, id
    """)}
    for module in db.execute("SELECT course_id, title FROM course_modules ORDER BY course_id, position"):
        courses[module["course_id"]]["modules"].append(module["title"])
    for lesson in course_lessons(db,user_id):
        courses[lesson["course_id"]]["lessons"].append(dict(lesson))
    orders = db.execute("""
        SELECT o.id, o.number, u.display_name AS customer, o.product_id,
               COALESCE(p.title, 'Заявка') AS title, o.status, o.total_minor AS amount_minor,
               o.currency, o.created_at
        FROM orders o JOIN users u ON u.id = o.user_id
        LEFT JOIN products p ON p.id = o.product_id
        WHERE o.user_id = ? ORDER BY o.created_at DESC, o.id DESC
    """, (user_id,))
    return {
        "courses": list(courses.values()),
        "products": [dict(row) for row in db.execute("SELECT id, title, description, course_id FROM products ORDER BY id")],
        "orders": [dict(row) for row in orders],
        "purchases": purchase_list(db, user_id)
    }


def check_fields(body, required, optional=()):
    if not set(required) <= body.keys() or not body.keys() <= set(required).union(optional):
        raise RequestError(422, "Проверьте состав полей формы.")


def field_text(body, key, limit, required=True):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise RequestError(422, "Проверьте значение поля " + key + ".")
    return value.strip()


def lookup(db, table, id_value):
    if type(id_value) is not int or not 0 < id_value < 2**63:
        raise RequestError(422, "Некорректный номер записи.")
    # table is a fixed application constant at every call site.
    row = db.execute("SELECT * FROM " + table + " WHERE id = ?", (id_value,)).fetchone()
    if row is None:
        raise RequestError(404, "Запись не найдена.")
    return row


def create_order(db, user_id, body):
    check_fields(body, {"product_id", "amount_minor"})
    lookup(db, "products", body["product_id"])
    amount = body["amount_minor"]
    if type(amount) is not int or not 0 <= amount <= 9_000_000_000_000:
        raise RequestError(422, "Введите неотрицательную сумму в копейках.")
    # The caller holds the database write lock for the entire operation.
    order_id = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM orders").fetchone()[0]
    number = str(order_id).zfill(4)
    db.execute("""
        INSERT INTO orders (id, user_id, product_id, status, number, total_minor, created_at)
        VALUES (?, ?, ?, 'Новый', ?, ?, ?)
    """, (order_id, user_id, body["product_id"], number, amount, int(time.time())))
    db.execute("INSERT INTO profile_history(user_id, kind, text) VALUES (?, 'order', ?)",
               (user_id, f"Заявка #{number} — {amount // 100},{amount % 100:02d} руб."))
    from processes import event
    event(db,"order-created",user_id,order_id)


def change_order(db, user_id, order_id, body):
    check_fields(body, {"status"})
    status = field_text(body, "status", 40)
    if status not in {"Новый", "Завершен", "Отменен"}:
        raise RequestError(422, "Неизвестный статус заказа.")
    order = lookup(db, "orders", order_id)
    if order["user_id"] != user_id:
        raise RequestError(404, "Заказ не найден.")
    if order["status"] == status:
        return
    if order["product_id"] is None and status == "Завершен":
        raise RequestError(422, "У заказа отсутствует продукт.")
    db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    purchase_ids = [row[0] for row in db.execute(
        "SELECT purchase_id FROM purchase_orders WHERE order_id = ?", (order_id,))]
    if not purchase_ids and status == "Завершен":
        purchase = db.execute("INSERT INTO purchases(user_id, product_id, starts_at) VALUES (?, ?, ?)",
                              (user_id, order["product_id"], int(time.time())))
        db.execute("INSERT INTO purchase_orders (purchase_id, order_id) VALUES (?, ?)",
                   (purchase.lastrowid, order_id))
        from processes import event
        event(db,"purchased",user_id,purchase.lastrowid)
    else:
        # A renewal can leave more than one paid order linked to a purchase.
        for purchase_id in purchase_ids:
            db.execute("""
                UPDATE purchases SET is_cancelled = NOT EXISTS (
                    SELECT 1 FROM purchase_orders po JOIN orders o ON o.id = po.order_id
                    WHERE po.purchase_id = purchases.id AND o.status = 'Завершен'
                ) WHERE id = ?
            """, (purchase_id,))
    db.execute("INSERT INTO profile_history(user_id, kind, text) VALUES (?, 'order', ?)",
               (user_id, f"Заказ #{order['number']} — {status}"))
    if status=="Завершен":
        from processes import event
        event(db,"paid",user_id,order_id)


def submit_answer(db,user_id,lesson_id,body):
    from office import write_office
    check_fields(body, {"answer","request_id"})
    lesson = lookup(db, "lessons", lesson_id)
    allowed=any(item["id"]==lesson_id and item["available"] for course in student_courses(db,user_id)
                if course["id"]==lesson["course_id"] for item in course["lessons"])
    if not allowed:
        raise RequestError(409,"Урок пока недоступен этому ученику.")
    write_office(db,user_id,"POST","/api/office/records/answers",{"title":lesson["title"],
        "fields":{"lesson":lesson_id,"answer":field_text(body,"answer",10000)},"request_id":body["request_id"]})


def write_catalog(db, user_id, method, path, body):
    if method == "POST" and path == "/api/courses":
        check_fields(body, {"title"})
        db.execute("INSERT INTO courses(title) VALUES (?)", (field_text(body, "title", 512),))
    elif method == "POST" and re.fullmatch(r"/api/courses/[0-9]{1,9}/modules", path):
        check_fields(body, {"title"})
        course_id = int(path.split("/")[3])
        lookup(db, "courses", course_id)
        db.execute("""INSERT INTO course_modules(course_id,position,title)
            SELECT ?,coalesce(max(position),-1)+1,? FROM course_modules WHERE course_id=?""",
            (course_id, field_text(body,"title",512), course_id))
    elif ((method == "POST" and re.fullmatch(r"/api/courses/[0-9]{1,9}/lessons", path)) or
          (method == "PATCH" and re.fullmatch(r"/api/courses/[0-9]{1,9}/lessons/[0-9]{1,9}", path))):
        required = {"title", "version"} if method == "PATCH" else {"title"}
        check_fields(body, required, {"body","is_stop","module_position"})
        if type(body.get("is_stop",False)) is not bool:
            raise RequestError(422,"Проверьте настройку стоп-урока.")
        course_id = int(path.split("/")[3])
        lookup(db, "courses", course_id)
        position=body.get("module_position")
        if position is not None and (type(position) is not int or not 0 <= position < 2**31 or not
            db.execute("SELECT 1 FROM course_modules WHERE course_id=? AND position=?",(course_id,position)).fetchone()):
            raise RequestError(422,"Раздел отсутствует в тренинге.")
        values = (field_text(body, "title", 512), field_text(body, "body", 30000, False), body.get("is_stop",False),position)
        if method == "POST":
            db.execute("INSERT INTO lessons(course_id,title,body,is_stop,module_position) VALUES(?,?,?,?,?)", (course_id,*values))
        else:
            if type(body["version"]) is not int or not db.execute("""UPDATE lessons SET
                title=?,body=?,is_stop=?,module_position=?,version=version+1 WHERE id=? AND course_id=? AND version=?""",
                (*values,int(path.split("/")[-1]),course_id,body["version"])).rowcount:
                raise RequestError(409,"Урок изменился. Откройте свежую версию.")
    elif method == "POST" and re.fullmatch(r"/api/lessons/[0-9]{1,9}/answer", path):
        submit_answer(db,user_id,int(path.split("/")[3]),body)
    elif method == "POST" and path == "/api/products":
        check_fields(body, {"title"}, {"description", "course_id"})
        course_id = body.get("course_id")
        if course_id is not None:
            lookup(db, "courses", course_id)
        db.execute("INSERT INTO products(title, description, course_id) VALUES (?, ?, ?)",
                   (field_text(body, "title", 512), field_text(body, "description", 10000, False), course_id))
    elif method == "POST" and path == "/api/orders":
        create_order(db, user_id, body)
    elif method == "PATCH" and re.fullmatch(r"/api/orders/[0-9]{1,9}", path):
        change_order(db, user_id, int(path.split("/")[-1]), body)
    else:
        raise RequestError(404, "Адрес API не найден.")
    return load_catalog(db, user_id)
