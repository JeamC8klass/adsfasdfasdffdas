"""Local CRM tasks and personal email drafts."""
from datetime import date
import re

from catalog import RequestError, check_fields, field_text


def load_workflow(db, user_id):
    profile = db.execute("SELECT display_name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    tasks = db.execute("""
        SELECT id, title, details, deadline, status, created_at FROM crm_tasks
        WHERE user_id = ? ORDER BY id DESC
    """, (user_id,))
    drafts = db.execute("""
        SELECT id, recipient, subject, body, version, updated_at FROM email_drafts
        WHERE user_id = ? ORDER BY updated_at DESC, id DESC
    """, (user_id,))
    return {"profile": dict(profile), "tasks": [dict(t) for t in tasks], "drafts": [dict(d) for d in drafts]}


def request_id(body):
    value = body.get("request_id")
    if value is not None and (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,80}", value)):
        raise RequestError(422, "Некорректный номер операции.")
    return value


def create_task(db, user_id, body):
    check_fields(body, {"title"}, {"details", "deadline", "request_id"})
    deadline = field_text(body, "deadline", 10, False)
    if deadline:
        try:
            if date.fromisoformat(deadline).isoformat() != deadline:
                raise ValueError
        except ValueError:
            raise RequestError(422, "Введите дату в формате ГГГГ-ММ-ДД.")
    db.execute("""
        INSERT INTO crm_tasks(user_id, title, details, deadline, request_id)
        VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id, request_id) DO NOTHING
    """, (user_id, field_text(body, "title", 240), field_text(body, "details", 5000, False),
          deadline, request_id(body)))


def change_task(db, user_id, task_id, body):
    check_fields(body, {"status"})
    status = field_text(body, "status", 20)
    if status not in {"В очереди", "В работе", "Готова"}:
        raise RequestError(422, "Неизвестное состояние задачи.")
    changed = db.execute("UPDATE crm_tasks SET status = ? WHERE user_id = ? AND id = ?", (status, user_id, task_id))
    if changed.rowcount == 0:
        raise RequestError(404, "Задача не найдена.")


def save_draft(db, user_id, body, draft_id=None):
    if draft_id is None:
        check_fields(body, {"subject", "body"}, {"request_id"})
    else:
        check_fields(body, {"subject", "body", "version"})
    subject = field_text(body, "subject", 512, False)
    content = field_text(body, "body", 18000, False)
    if not (subject or content):
        raise RequestError(422, "Введите тему или текст письма.")
    if draft_id is None:
        db.execute("""
            INSERT INTO email_drafts(user_id, recipient, subject, body, request_id)
            SELECT id, email, ?, ?, ? FROM users WHERE id = ?
            ON CONFLICT(user_id, request_id) DO NOTHING
        """, (subject, content, request_id(body), user_id))
        return
    version = body["version"]
    if type(version) is not int or not 0 < version < 2**63:
        raise RequestError(422, "Неверная версия черновика.")
    existing = db.execute("SELECT version, subject, body FROM email_drafts WHERE user_id = ? AND id = ?",
                          (user_id, draft_id)).fetchone()
    if not existing:
        raise RequestError(404, "Черновик не найден.")
    if existing["subject"] == subject and existing["body"] == content:
        return
    if existing["version"] != version:
        raise RequestError(409, "Черновик изменился в другом окне. Откройте свежую копию перед редактированием.")
    db.execute("""
        UPDATE email_drafts SET subject = ?, body = ?, version = version + 1, updated_at = strftime('%s','now')
        WHERE id = ? AND user_id = ?
    """, (subject, content, draft_id, user_id))


def write_workflow(db, user_id, method, path, body):
    match = re.fullmatch(r"/api/workflow/(tasks|drafts)(?:/([0-9]{1,9}))?", path)
    if not match:
        raise RequestError(404, "Адрес API не найден.")
    kind, number = match.groups()
    if kind == "tasks" and method == "POST" and number is None:
        create_task(db, user_id, body)
    elif kind == "tasks" and method == "PATCH" and number is not None:
        change_task(db, user_id, int(number), body)
    elif kind == "drafts" and method == "POST" and number is None:
        save_draft(db, user_id, body)
    elif kind == "drafts" and method == "PATCH" and number is not None:
        save_draft(db, user_id, body, int(number))
    else:
        raise RequestError(405, "Метод не поддерживается.")
    return load_workflow(db, user_id)
