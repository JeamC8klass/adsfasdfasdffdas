"""Local data and validation for cabinet sections and profile operations."""
import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from catalog import RequestError
from office_config import ACTIONS, RECORDS, ROW_ACTIONS, SETTINGS


def fail(message, status=422):
    raise RequestError(status, message)


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def record(db, kind, number):
    row = db.execute("SELECT * FROM office_records WHERE section=? AND id=?", (kind, number)).fetchone()
    if not row:
        fail("Запись не найдена в этом разделе.", 404)
    return dict(row, fields=json.loads(row["fields"]))


def custom_values(db, uid):
    return rows(db, """SELECT f.id, f.label AS title, coalesce(v.value_text,'') AS value
        FROM profile_fields f LEFT JOIN profile_field_values v ON v.field_id=f.id AND v.user_id=?
        ORDER BY f.id""", (uid,))


def process_options(db):
    return {
        "courses": rows(db, "SELECT id,title FROM courses ORDER BY title"),
        "lessons": rows(db, "SELECT l.id,c.title || ' / ' || l.title AS title FROM lessons l JOIN courses c ON c.id=l.course_id ORDER BY l.id"),
        "groups": rows(db, "SELECT id, name AS title FROM user_groups ORDER BY name"),
        "products": rows(db, "SELECT id,title FROM products ORDER BY title"),
    }


def state(db, uid):
    items = [dict(r, fields=json.loads(r["fields"])) for r in db.execute(
        "SELECT * FROM office_records WHERE owner_id IS NULL OR owner_id=? ORDER BY id DESC", (uid,))]
    events = rows(db, "SELECT * FROM office_events WHERE user_id=? ORDER BY id DESC", (uid,))
    settings = {r["section"]: {"fields": json.loads(r["fields"]), "version": r["version"]}
                for r in db.execute("SELECT * FROM office_settings")}
    options = {
        **process_options(db),
        "custom": custom_values(db, uid),
        "orders": rows(db,"SELECT id,number AS title FROM orders WHERE user_id=? ORDER BY id DESC",(uid,)),
        "purchases": rows(db,"SELECT p.id,t.title FROM purchases p JOIN products t ON t.id=p.product_id WHERE p.user_id=? ORDER BY p.id DESC",(uid,)),
        "confirmations": rows(db, "SELECT id,email AS title FROM signup_confirmations WHERE confirmed=0 ORDER BY id"),
        "blocks": rows(db,"SELECT id,widget_id,content AS title,hidden FROM widget_blocks ORDER BY id"),
        "coupons": rows(db, "SELECT id,code AS title,promo_id,used FROM office_coupons WHERE user_id=? ORDER BY id DESC", (uid,)),
        "duplicates": rows(db, """SELECT u.id,u.display_name AS title,u.email FROM office_duplicates d
            JOIN users u ON u.id=d.duplicate_id WHERE d.main_id=? AND d.merged=0""", (uid,)),
    }
    totals = {}
    for r in db.execute("""SELECT record_id,action,count(*),sum(amount) FROM office_events
            WHERE record_id IS NOT NULL GROUP BY record_id,action"""):
        totals.setdefault(r[0], {})[r[1]] = {"count": r[2], "sum": r[3]}
    for r in db.execute("SELECT record_id,kind,count(*) FROM office_members WHERE record_id IS NOT NULL GROUP BY record_id,kind"):
        totals.setdefault(r[0], {}).setdefault(r[1], {})["members"] = r[2]
    for r in db.execute("""SELECT m.record_id,count(*) FROM office_members m JOIN office_records s ON s.id=m.record_id
        WHERE m.kind='enroll' AND EXISTS (SELECT 1 FROM active_training_purchases p WHERE p.user_id=m.user_id
        AND p.product_id=json_extract(s.fields,'$.product')) GROUP BY m.record_id"""):
        totals[r[0]]["paid"] = r[1]
    rooms = {r[0]:r[1] for r in db.execute("""SELECT record_id,action FROM office_events WHERE id IN
        (SELECT max(id) FROM office_events WHERE action IN ('webinar-start','webinar-end') GROUP BY record_id)""")}
    metrics = {}
    for key, table in [("Заказы", "orders"), ("Покупки", "purchases"), ("Задачи", "crm_tasks")]:
        metrics[key] = db.execute(f"SELECT count(*) FROM {table} WHERE user_id=?", (uid,)).fetchone()[0]
    metrics["Посещения"] = sum(e["action"] in ("visit", "ad-visit") for e in events)
    metrics["Пользователи"] = db.execute("""SELECT count(*) FROM users WHERE id NOT IN
        (SELECT duplicate_id FROM office_duplicates WHERE merged=1)""").fetchone()[0]
    return {"records": items, "events": events, "saved": settings, "options": options, "metrics": metrics,
            "members": rows(db, "SELECT * FROM office_members WHERE user_id=?", (uid,)),
            "totals": totals, "rooms": rooms,
            "balance": balance(db, uid), "definitions": RECORDS, "settings": SETTINGS,
            "processes": {r["process_id"]:dict(r) for r in db.execute("""SELECT process_id,published,trigger,
                coalesce(json_extract(graph,'$.object'),'user') object_type FROM process_designs""")},
            "actions": ACTIONS, "row_actions": ROW_ACTIONS}


def setting(db, section):
    saved = db.execute("SELECT fields FROM office_settings WHERE section=?", (section,)).fetchone()
    return json.loads(saved[0]) if saved else {}


def register_student(db, name, email, phone=""):
    existing = db.execute("""SELECT id FROM users WHERE email=? COLLATE NOCASE AND id NOT IN
        (SELECT duplicate_id FROM office_duplicates WHERE merged=1) ORDER BY id LIMIT 1""",(email,)).fetchone()
    if existing:
        return existing[0], False
    uid = db.execute("""INSERT INTO users(display_name,first_name,email,phone,registered_at)
        VALUES(?,?,?,?,CAST(strftime('%s','now') AS INTEGER))""", (name,name,email,phone)).lastrowid
    db.execute("INSERT INTO profile_history(user_id,kind,text) VALUES(?,'registration','Создан тестовый пользователь')", (uid,))
    from processes import event
    event(db,"registered",uid,uid)
    return uid, True


def set_group_membership(db, uid, group_id, present):
    group = db.execute("SELECT name FROM user_groups WHERE id=?", (group_id,)).fetchone()
    if not group:
        fail("Группа не найдена.", 404)
    if present:
        changed = db.execute("INSERT OR IGNORE INTO group_memberships VALUES (?, ?)", (uid, group_id))
        verb = "добавлен в группу"
    else:
        changed = db.execute("DELETE FROM group_memberships WHERE user_id=? AND group_id=?", (uid, group_id))
        verb = "удалён из группы"
    if changed.rowcount:
        db.execute("INSERT INTO profile_history(user_id,kind,text) VALUES(?,'group',?)",
                   (uid, f"Пользователь {verb} {group['name']}"))
    return group['name']


def balance(db, uid):
    return db.execute("""SELECT COALESCE(SUM(amount),0) FROM office_events WHERE user_id=?
        AND action IN ('bonus-add','bonus-subtract')""", (uid,)).fetchone()[0]


def validate_ref(db, uid, source, value):
    if type(value) is not int or not 0 < value < 2**63:
        fail("Выберите запись из списка.")
    if source in RECORDS:
        obj = record(db, source, value)
        if obj["owner_id"] not in (None, uid):
            fail("Запись отсутствует у выбранного пользователя.", 404)
        return
    tables = {"courses":"courses", "lessons":"lessons", "products":"products", "groups":"user_groups", "custom":"profile_fields"}
    if source == "coupons":
        match = db.execute("SELECT 1 FROM office_coupons WHERE id=? AND user_id=? AND used=0", (value, uid))
    elif source == "confirmations":
        match = db.execute("SELECT 1 FROM signup_confirmations WHERE id=? AND confirmed=0", (value,))
    elif source in ("orders","purchases"):
        match = db.execute(f"SELECT 1 FROM {source} WHERE id=? AND user_id=?",(value,uid))
    elif source == "blocks":
        match = db.execute("SELECT 1 FROM widget_blocks WHERE id=?",(value,))
    elif source == "duplicates":
        match = db.execute("SELECT 1 FROM office_duplicates WHERE duplicate_id=? AND main_id=? AND merged=0", (value, uid))
    else:
        match = db.execute(f"SELECT 1 FROM {tables[source]} WHERE id=?", (value,))
    if match.fetchone() is None:
        fail("Запись больше недоступна.", 409)


def fields(db, uid, specs, data):
    if not isinstance(data, dict) or set(data) - {s["key"] for s in specs}:
        fail("Проверьте поля формы.")
    result = {}
    for spec in specs:
        key, kind = spec["key"], spec["kind"]
        v = data.get(key, spec.get("default"))
        if isinstance(v, str):
            v = v.strip()
        if v is None or v == "":
            if spec["required"]:
                fail("Заполните поле «" + spec["label"] + "».")
            continue
        if kind == "ref":
            validate_ref(db, uid, spec["source"], v)
        elif kind in ("positive", "percent"):
            if type(v) is not int or not 1 <= v <= (100 if kind == "percent" else 10**8):
                fail("Проверьте число в поле «" + spec["label"] + "».")
        elif kind in ("money","price"):
            try:
                amount = Decimal(str(v))
                if not amount.is_finite() or not 0 <= amount <= 10**9 or (not amount and kind=="money") or amount != amount.quantize(Decimal(".01")):
                    raise ValueError
                v = float(amount)
            except (InvalidOperation, ValueError):
                fail("Введите положительную сумму с точностью до копейки.")
        else:
            if not isinstance(v, str) or len(v) > (10000 if kind in ("textarea", "lines") else 512):
                fail("Недопустимое значение поля «" + spec["label"] + "».")
            if kind == "select" and v not in spec["options"]:
                fail("Выберите значение из списка.")
            if kind == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", v):
                fail("Введите корректный email.")
            if kind == "url":
                try:
                    parts = urlsplit(v)
                    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
                        raise ValueError
                except ValueError:
                    fail("Укажите HTTP(S)-адрес без данных входа.")
            if kind in ("date","datetime-local"):
                try:
                    if kind == "date":
                        v = date.fromisoformat(v).isoformat()
                    else:
                        v = datetime.fromisoformat(v).isoformat(timespec="minutes")
                except ValueError:
                    fail("Проверьте дату.")
        result[key] = v
    return result


def create_record(db, section, title, values):
    return db.execute("INSERT INTO office_records(section,title,fields) VALUES(?,?,?)",
                      (section, title, json.dumps(values, ensure_ascii=False))).lastrowid


def save_record(db, uid, section, body, number=None):
    if section not in RECORDS:
        fail("Раздел не найден.", 404)
    title = body.get("title")
    if not isinstance(title, str) or not 0 < len(title.strip()) <= 512:
        fail("Укажите название (до 512 символов).")
    values = fields(db, uid, RECORDS[section]["fields"], body.get("fields"))
    if values.get("start","") > values.get("end","9999"):
        fail("Дата завершения предшествует дате начала.")
    if section == "processes" and values["step"] == "Добавить в группу" and not values.get("group"):
        fail("Выберите группу для операции.")
    if section == "mailing-list" and not (values.get("template") or values.get("body")):
        fail("Выберите шаблон или введите текст рассылки.")
    if number is None:
        number = create_record(db, section, title.strip(), values)
        if section in ("answers", "quality-all"):
            db.execute("UPDATE office_records SET owner_id=? WHERE id=?", (uid, number))
            if section=="answers":
                from processes import event
                event(db,"answer",uid,number)
        return number
    existing = record(db, section, number)
    if existing["owner_id"] not in (None, uid):
        fail("Запись отсутствует у выбранного пользователя.", 404)
    version = body.get("version")
    if type(version) is not int or existing["version"] != version:
        fail("Запись уже изменилась. Откройте свежую версию.", 409)
    for internal in ("user_id", "hidden"):
        if internal in existing["fields"]:
            values[internal] = existing["fields"][internal]
    db.execute("UPDATE office_records SET title=?, fields=?, version=version+1 WHERE id=?",
               (title.strip(), json.dumps(values, ensure_ascii=False), number))
    return number


def save_settings(db, uid, section, body):
    if section not in SETTINGS:
        fail("Настройки не найдены.", 404)
    values = fields(db, uid, SETTINGS[section], body.get("fields"))
    previous = db.execute("SELECT version FROM office_settings WHERE section=?", (section,)).fetchone()
    if type(body.get("version")) is not int or body["version"] != (previous[0] if previous else 0):
        fail("Настройки изменились в другом окне.", 409)
    db.execute("""INSERT INTO office_settings(section,fields,version) VALUES(?,?,1)
        ON CONFLICT(section) DO UPDATE SET fields=excluded.fields,version=office_settings.version+1""",
               (section, json.dumps(values, ensure_ascii=False)))


def log_event(db, uid, key, subject, detail="", rid=None, amount=0):
    db.execute("INSERT INTO office_events(user_id,action,subject,detail,record_id,amount) VALUES(?,?,?,?,?,?)",
               (uid, key, subject, detail, rid, amount))


def write_office(db, uid, method, path, body):
    from office_actions import execute
    token = body.get("request_id")
    if not isinstance(token,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{10,80}", token):
        fail("Требуется номер операции.")
    signature = hashlib.sha256(json.dumps([uid,method,path,body],sort_keys=True).encode()).hexdigest()
    prior = db.execute("SELECT signature,result FROM office_operations WHERE request_id=?", (token,)).fetchone()
    if prior:
        if prior["signature"] != signature:
            fail("Номер операции уже использован для другой записи.", 409)
        return json.loads(prior["result"])
    match = re.fullmatch(r"/api/office/(records|settings|actions)/([a-z-]+)(?:/([0-9]{1,12}))?", path)
    if not match:
        fail("Адрес не найден.", 404)
    area, key, number = match.groups()
    result = {"message":"Изменения сохранены."}
    if area == "records" and ((method=="POST" and not number) or (method=="PATCH" and number)):
        result["id"] = save_record(db, uid, key, body, int(number) if number else None)
    elif area == "settings" and method == "PUT" and not number:
        save_settings(db, uid, key, body)
    elif area == "actions" and method == "POST" and not number and key in ACTIONS:
        params = fields(db, uid, ACTIONS[key]["fields"], body.get("fields"))
        result["message"] = execute(db, uid, key, params)
    else:
        fail("Операция недоступна по этому адресу.", 405)
    db.execute("INSERT INTO office_operations VALUES(?,?,?)",(token,signature,json.dumps(result)))
    return result
