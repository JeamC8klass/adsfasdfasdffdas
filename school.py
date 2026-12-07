"""Local seat reservations and registration for a lesson."""
import re

from catalog import RequestError, check_fields, field_text
from office import register_student, setting
from office_actions import simulate_delivery


def load_school(db):
    slots = db.execute("""
        SELECT s.id, s.label, s.capacity - COUNT(a.email) AS remaining
        FROM certification_slots s LEFT JOIN certification_signups a ON a.slot_id = s.id
        GROUP BY s.id ORDER BY s.id
    """)
    return {"slots": [dict(row) for row in slots]}


def email_address(body):
    email = field_text(body, "email", 254).casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise RequestError(422, "Введите корректный электронный адрес.")
    return email


def write_school(db, method, path, body, user_id=1):
    if method != "POST":
        raise RequestError(405, "Метод не поддерживается.")
    if path == "/api/school/certification":
        check_fields(body, {"slot_id", "email"})
        slot_id = body["slot_id"]
        if type(slot_id) is not int or not 0 < slot_id < 2**63:
            raise RequestError(422, "Выберите дату аттестации.")
        email = email_address(body)
        school = load_school(db)
        slot = next((s for s in school["slots"] if s["id"] == slot_id), None)
        if slot is None:
            raise RequestError(404, "Дата аттестации не найдена.")
        duplicate = db.execute("SELECT 1 FROM certification_signups WHERE slot_id = ? AND email = ?",
                               (slot_id, email)).fetchone() is not None
        if not duplicate:
            if not slot["remaining"]:
                raise RequestError(409, "На эту дату свободных мест нет.", school)
            # The request handler acquired the SQLite write lock before counting seats.
            db.execute("INSERT INTO certification_signups(slot_id, email) VALUES (?, ?)", (slot_id, email))
    elif path == "/api/school/lesson-signup":
        check_fields(body, {"email", "name", "phone"})
        email = email_address(body)
        name = field_text(body, "name", 255)
        phone = field_text(body, "phone", 64)
        if not re.fullmatch(r"[+\d()\s.\-]+", phone) or not 5 <= sum(c.isdigit() for c in phone) <= 15:
            raise RequestError(422, "Проверьте номер телефона.")
        inserted = db.execute("""
            INSERT INTO lesson_signups(email, name, phone) VALUES (?, ?, ?)
            ON CONFLICT(email) DO NOTHING
        """, (email, name, phone))
        duplicate = inserted.rowcount == 0
        confirmation = setting(db, "user-settings")
        if not duplicate and confirmation.get("confirmation") == "Включено":
            db.execute("INSERT INTO signup_confirmations(email) VALUES(?)", (email,))
            message = confirmation.get("subject") or "Подтверждение email"
            if confirmation.get("body"):
                message += "\n" + confirmation["body"]
            simulate_delivery(db, user_id, "Email", email, message)
        pending = db.execute("SELECT id FROM signup_confirmations WHERE email=? AND confirmed=0", (email,)).fetchone()
        if not pending:
            register_student(db, name, email, phone)
        return {**load_school(db), "already_registered": duplicate, "pending_confirmation": bool(pending)}
    else:
        raise RequestError(404, "Адрес API не найден.")
    return {**load_school(db), "already_registered": duplicate}
