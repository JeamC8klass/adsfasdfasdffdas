"""Run the offline profile application using Python 3 and SQLite."""
import argparse
import auth
import processes
import role_api
import errno
import hashlib
import json
import mimetypes
import re
import socket
import sqlite3
import sys
import time
import webbrowser
from contextlib import closing
from datetime import date, datetime, timezone
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer
from urllib.parse import unquote, urlsplit

from catalog import RequestError, add_modules_schema, check_fields, enrolled_courses, field_text, load_catalog, purchase_list, write_catalog
from workflow import load_workflow, request_id, write_workflow
from school import load_school, write_school
from office import balance, custom_values, set_group_membership, setting, state as office_state, write_office


ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DEFAULT_DB = ROOT / "data" / "cabinet.sqlite3"
DEMO_USER = 1
BOOL_FIELDS = {"auto_name", "sms_disabled", "mail_general"}
STR_FIELDS = {
    "display_name", "first_name", "last_name", "email", "phone", "country",
    "city", "gender", "birth_date", "note", "subscribe_status", "main_transport",
    "manager", "facebook", "vk", "yandex_id",
}
SELECT_OPTIONS = {
    "gender": {"Не указан", "Мужской", "Женский"},
    "subscribe_status": {"Все сообщения", "Только уведомления (без рассылок)", "Ничего из этого"},
    "main_transport": {"Автоматический выбор"},
}
DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
MONTHS = ("Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек")
ROUTE_PATHS = {
    "/", "/index.html", "/pl/user/user/index", "/user/control/user/index",
}
for user_id in ("1", "414868712"):
    for route in (
        "/user/control/user/update/id/{id}", "/user/control/user/update/id/{id}/part/groups",
        "/teach/control/stat/user/id/{id}", "/teach/control/stat/userComments/id/{id}",
        "/notifications/control/messages/user/id/{id}", "/user/control/user/surveys/id/{id}",
        "/user/control/user/commentsWebinar/id/{id}", "/user/control/user/questionary/userId/{id}",
        "/teach/control/stat/userTrainingFeedback/userId/{id}", "/pl/{id}",
    ):
        ROUTE_PATHS.add(route.format(id=user_id))


def connect(path):
    db = sqlite3.connect(str(path), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def migrate(db, target, filename):
    if db.execute("PRAGMA user_version").fetchone()[0] >= target:
        return
    try:
        db.executescript((ROOT / filename).read_text(encoding="utf-8"))
    except sqlite3.OperationalError:
        db.rollback()
        # A second local process may have finished this migration while we waited.
        if db.execute("PRAGMA user_version").fetchone()[0] < target:
            raise


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        new_database = db.execute("PRAGMA user_version").fetchone()[0] == 0
        migrate(db, 1, "schema.sql")
        migrate(db, 2, "catalog.sql")
        add_modules_schema(db, ROOT, new_database)
        migrate(db, 4, "workflow.sql")
        migrate(db, 5, "school.sql")
        migrate(db, 6, "contacts.sql")
        migrate(db, 7, "contact_details.sql")
        migrate(db, 8, "office.sql")
        migrate(db, 9, "access.sql")
        migrate(db, 10, "staff_processes.sql")
        if db.execute("PRAGMA user_version").fetchone()[0] != 10:
            raise RuntimeError("Неизвестная версия локальной базы данных.")
        seed = ROOT / "groups_seed.json"
        if new_database and seed.is_file():
            names = json.loads(seed.read_text(encoding="utf-8"))
            if not isinstance(names, list) or not names or not all(isinstance(name, str) and name.strip() for name in names):
                raise RuntimeError("Неверный формат списка групп.")
            with db:
                db.execute("BEGIN IMMEDIATE")
                current = [row[0] for row in db.execute("SELECT name FROM user_groups ORDER BY id")]
                if current == ["Демонстрационная группа", "Группа 2", "Группа 3"] and not db.execute("SELECT 1 FROM group_memberships LIMIT 1").fetchone():
                    db.execute("DELETE FROM user_groups")
                    db.executemany("INSERT INTO user_groups(id, name) VALUES (?, ?)", enumerate(names, 1))


def dated_entry(row):
    timestamp = datetime.fromtimestamp(row["occurred_at"], timezone.utc)
    return {
        "id": row["id"], "kind": row["kind"], "text": row["text"],
        "date": f"{DAYS[timestamp.weekday()]} {timestamp.day:02d} {MONTHS[timestamp.month - 1]} {timestamp.year}",
        "time": timestamp.strftime("%H:%M"),
    }


def snapshot(db, uid=DEMO_USER):
    profile = dict(db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    for field in BOOL_FIELDS:
        profile[field] = bool(profile[field])
    groups = db.execute("""
        SELECT g.id, g.name, (m.group_id IS NOT NULL) AS member
        FROM user_groups AS g LEFT JOIN group_memberships AS m
          ON m.group_id = g.id AND m.user_id = ?
        ORDER BY g.id
    """, (uid,))
    history = db.execute("""
        SELECT id, occurred_at, text, kind FROM profile_history
        WHERE user_id = ? ORDER BY occurred_at DESC, id DESC
    """, (uid,))
    return {
        "profile": profile,
        "users": [dict(row) for row in db.execute("""SELECT id,display_name,email,country,phone,city,last_name
            FROM users WHERE id NOT IN (SELECT duplicate_id FROM office_duplicates WHERE merged=1)
            ORDER BY id DESC""")],
        "bonus_minor": balance(db, uid),
        "custom_fields": custom_values(db, uid),
        "public_settings": setting(db, "public-settings"),
        "school_settings": {key: setting(db, key) for key in ("site-settings", "appearance", "site-menu")},
        "liked": bool(db.execute("SELECT 1 FROM office_members WHERE user_id=? AND kind='like'",(uid,)).fetchone()),
        "paid_until": (db.execute("SELECT detail FROM office_events WHERE action='bill' ORDER BY id DESC LIMIT 1").fetchone() or [None])[0],
        "contacts": [dict(row) for row in db.execute("""
            SELECT id, kind, summary, manager, phone, occurred_at, description, transcript,
                   finish_status, direction, failed_reason FROM contacts
            WHERE user_id = ? ORDER BY occurred_at DESC, id DESC
        """, (uid,))],
        "purchases": purchase_list(db, uid),
        "enrolled_courses": enrolled_courses(db, uid),
        "orders": [dict(row) for row in db.execute("""
            SELECT id, number, total_minor, currency, status, created_at FROM orders
            WHERE user_id = ? ORDER BY created_at DESC, id DESC
        """, (uid,))],
        "groups": [dict(row, member=bool(row["member"])) for row in groups],
        "history": [dated_entry(row) for row in history],
    }


def add_history(db, kind, text, uid=DEMO_USER):
    db.execute("INSERT INTO profile_history(user_id, kind, text) VALUES (?, ?, ?)",
               (uid, kind, text))


def update_profile(db, body, uid=DEMO_USER):
    changes = {}
    for key, value in body.items():
        if key == "group_ids":
            update_memberships(db, value, uid)
            continue
        if key in BOOL_FIELDS:
            if type(value) is not bool:
                raise RequestError(422, "Для переключателя требуется true или false.")
        elif key in STR_FIELDS:
            if not isinstance(value, str) or len(value) > (10000 if key == "note" else 512):
                raise RequestError(422, "Проверьте тип или длину значения поля " + key + ".")
            value = value.strip()
            if key in SELECT_OPTIONS and value not in SELECT_OPTIONS[key]:
                raise RequestError(422, "Значение отсутствует в списке вариантов.")
            if key == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
                raise RequestError(422, "Введите корректный адрес электронной почты.")
            if key == "birth_date" and value:
                try:
                    if date.fromisoformat(value).isoformat() != value:
                        raise ValueError
                except ValueError:
                    raise RequestError(422, "Введите дату в формате ГГГГ-ММ-ДД.")
        else:
            raise RequestError(422, "Неизвестное поле профиля.")
        changes[key] = value

    current = dict(db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    resulting = {**current, **changes}
    if resulting["auto_name"] and {"first_name", "last_name", "email", "auto_name", "display_name"} & changes.keys():
        name = " ".join(v for v in (resulting["first_name"], resulting["last_name"]) if v)
        changes["display_name"] = name or resulting["email"].split("@")[0]
    elif "display_name" in changes and not changes["display_name"]:
        raise RequestError(422, "Укажите имя для отображения.")
    changes = {key: val for key, val in changes.items() if current[key] != val}
    if changes:
        # Column names come exclusively from the field sets above; values are bound.
        assignments = ", ".join(key + " = ?" for key in changes)
        db.execute("UPDATE users SET " + assignments + " WHERE id = ?", (*changes.values(), uid))
        add_history(db, "profile", "Изменены данные профиля", uid)


def update_group(db, group_id, body, uid=DEMO_USER):
    if body.keys() != {"member"} or type(body["member"]) is not bool:
        raise RequestError(422, "Укажите значение member как true или false.")
    set_group_membership(db, uid, group_id, body["member"])


def update_memberships(db, ids, uid=DEMO_USER):
    if not isinstance(ids, list) or any(type(item) is not int for item in ids):
        raise RequestError(422, "Передайте список номеров групп.")
    wanted = set(ids)
    existing = {row[0] for row in db.execute("SELECT id FROM user_groups")}
    if not wanted <= existing:
        raise RequestError(422, "Одна из выбранных групп отсутствует.")
    current = {row[0] for row in db.execute("SELECT group_id FROM group_memberships WHERE user_id = ?",
                                            (uid,))}
    for group_id in sorted(current ^ wanted):
        update_group(db, group_id, {"member": group_id in wanted}, uid)


def add_note(db, body, uid=DEMO_USER):
    if body.keys() != {"text"} or not isinstance(body["text"], str):
        raise RequestError(422, "Укажите текст примечания.")
    text = body["text"].strip()
    if not 1 <= len(text) <= 10000:
        raise RequestError(422, "Примечание должно содержать от 1 до 10 000 символов.")
    add_history(db, "note", text, uid)


def add_contact(db, body, uid=DEMO_USER):
    check_fields(body, {"kind", "summary", "occurred_at", "request_id"},
                 {"email", "manager", "description", "transcript", "direction", "finish_status", "failed_reason"})
    kind = field_text(body, "kind", 10)
    if kind not in {"Звонок", "Встреча", "Скайп"}:
        raise RequestError(422, "Выберите тип коммуникации.")
    timestamp = body["occurred_at"]
    if type(timestamp) is not int or not 0 <= timestamp <= 253402300799:
        raise RequestError(422, "Введите дату и время контакта.")
    operation = request_id(body)
    if operation is None:
        raise RequestError(422, "Отсутствует номер операции.")
    summary = field_text(body, "summary", 4000)
    profile = db.execute("SELECT email, manager, phone FROM users WHERE id = ?", (uid,)).fetchone()
    if "email" in body and field_text(body, "email", 512).casefold() != profile["email"].casefold():
        raise RequestError(422, "Пользователь с таким email отсутствует в локальном кабинете.")
    manager = field_text(body, "manager", 512, False) if "manager" in body else profile["manager"]
    status = field_text(body, "finish_status", 60, False) or "Еще не завершено"
    direction = field_text(body, "direction", 40, False)
    reason = field_text(body, "failed_reason", 60, False)
    if status not in {"Еще не завершено", "Контакт состоялся", "Контакт не состоялся"}:
        raise RequestError(422, "Выберите результат контакта.")
    if direction not in {"", "Входящий", "Исходящий"} or reason not in {"", "Не отвечает", "Неверный телефон", "Телефон недоступен"}:
        raise RequestError(422, "Проверьте направление и причину.")
    inserted = db.execute("""
        INSERT INTO contacts(user_id, kind, summary, manager, phone, occurred_at, request_id,
                             description, transcript, finish_status, direction, failed_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, request_id) DO NOTHING
    """, (uid, kind, summary, manager, profile["phone"], timestamp, operation,
          field_text(body, "description", 5000, False), field_text(body, "transcript", 10000, False),
          status, direction, reason if status == "Контакт не состоялся" else ""))
    if inserted.rowcount:
        add_history(db, "contact", f"{kind} — {summary}", uid)


def catalog_paths():
    paths = set(ROUTE_PATHS)
    catalog = WEB / "views.json"
    if not catalog.exists():
        return paths

    def scan(item):
        if isinstance(item, dict):
            for key, value in item.items():
                scan(key)
                scan(value)
        elif isinstance(item, list):
            for value in item:
                scan(value)
        elif isinstance(item, str) and item.startswith("/") and not item.startswith("//"):
            path = urlsplit(item).path.rstrip("/")
            for user_id in ("1", "414868712"):
                paths.add(path.replace("{id}", user_id).replace(":id", user_id)
                         .replace("/414868712", "/" + user_id))

    scan(json.loads(catalog.read_text(encoding="utf-8")))
    return paths


def instance_id(db_path):
    identity = f"{ROOT}\n{Path(db_path).resolve()}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


class CabinetServer(ThreadingHTTPServer):
    request_queue_size = 64

    def service_actions(self):
        if time.monotonic() >= getattr(self,"next_tick",0):
            self.next_tick=time.monotonic()+1
            with closing(connect(self.db_path)) as db:
                processes.tick(db)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class LocalHandler(BaseHTTPRequestHandler):
    server_version = "LocalCabinet/1"

    def answer(self, status, data, media):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
                         "form-action 'self'; frame-ancestors 'none'; base-uri 'self'")
        if getattr(self,"session_cookie",None):
            self.send_header("Set-Cookie",self.session_cookie)
            self.session_cookie=None
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, status, payload):
        self.answer(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8")

    def json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Требуется формат application/json.")
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise RequestError(411, "Требуется Content-Length.")
        if size < 0 or size > 65536:
            raise RequestError(413, "Размер запроса превышает допустимый.")
        try:
            obj = json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, RecursionError):
            raise RequestError(400, "Не удалось прочитать JSON.")
        if not isinstance(obj, dict):
            raise RequestError(400, "Ожидается объект JSON.")
        return obj

    def user_id(self, db):
        value = self.headers.get("X-Local-User", str(DEMO_USER))
        if not re.fullmatch(r"[1-9][0-9]{0,12}", value):
            raise RequestError(422, "Некорректный номер пользователя.")
        uid = int(value)
        merged = db.execute("SELECT main_id FROM office_duplicates WHERE duplicate_id=? AND merged=1", (uid,)).fetchone()
        if merged:
            uid = merged[0]
        if not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
            raise RequestError(404, "Пользователь не найден.")
        return uid

    def serve_file(self, path):
        normalized = re.sub(r"/(id|userId)/[0-9]{1,13}(?=/|$)", r"/\1/1", path.rstrip("/"))
        if re.fullmatch(r"/pl/[0-9]{1,13}", normalized):
            normalized = "/pl/1"
        if path in {"/","/login","/learn","/desk","/accounts","/index.html","/access.html"} or normalized in self.server.app_paths:
            with closing(connect(self.server.db_path)) as db:
                account=auth.identity(db,self.headers.get("Cookie"))
            admin_shell = account and account["role"]=="admin" and path not in {"/login","/desk","/accounts","/learn","/access.html"}
            file = WEB / ("index.html" if admin_shell else "access.html")
        else:
            file = (WEB / path.lstrip("/")).resolve()
        if WEB not in file.parents or not file.is_file():
            raise RequestError(404, "Страница не найдена.")
        media = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        if file.suffix in {".html", ".css", ".js", ".json"}:
            media += "; charset=utf-8"
        self.answer(200, file.read_bytes(), media)

    def read(self, path):
        if path == "/api/school":
            with closing(connect(self.server.db_path)) as db:
                self.send_json(200,load_school(db))
            return
        if path == "/api/instance":
            self.send_json(200, {"instance": instance_id(self.server.db_path)})
        elif path.startswith("/api/"):
            with closing(connect(self.server.db_path)) as db:
                db.execute("BEGIN")
                account=auth.identity(db,self.headers.get("Cookie"))
                if not account:
                    raise RequestError(401,"Войдите в локальную школу.")
                info=role_api.read(db,account,path)
                if info is not None:
                    self.send_json(200,info)
                    return
                uid = self.user_id(db)
                if path == "/api/office":
                    info = office_state(db, uid)
                elif path == "/api/profile":
                    info = snapshot(db, uid)
                elif path == "/api/catalog":
                    info = load_catalog(db, uid)
                elif path == "/api/workflow":
                    info = load_workflow(db, uid)
                elif path == "/api/school":
                    info = load_school(db)
                else:
                    raise RequestError(404,"Адрес API не найден.")
            self.send_json(200, info)
        else:
            self.serve_file(path)

    def write(self, path):
        origin = self.headers.get("Origin")
        if (origin is not None and origin != "http://" + self.headers["Host"]) or self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise RequestError(403, "Изменение доступно со страницы локального приложения.")
        body = self.json_body()
        group_match = re.fullmatch(r"/api/groups/([0-9]{1,9})", path)
        with closing(connect(self.server.db_path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous=self.headers.get("Cookie")
            if path=="/api/login" and self.command=="POST":
                cookie=auth.login(db,body,previous)
                db.commit()
                self.session_cookie=cookie
                self.send_json(200,{"ok":True})
                return
            account=auth.identity(db,previous)
            if path in ("/api/school/lesson-signup","/api/school/certification"):
                uid=self.user_id(db) if account and account["role"]=="admin" else DEMO_USER
                result=write_school(db,self.command,path,body,uid)
                db.commit()
                self.send_json(200,result)
                return
            if not account:
                raise RequestError(401,"Войдите в локальную школу.")
            if path=="/api/logout" and self.command=="POST":
                db.execute("DELETE FROM local_sessions WHERE digest=?",(auth.cookie_digest(previous),))
                db.commit()
                self.session_cookie=f"{auth.COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                self.send_json(200,{"ok":True})
                return
            result=role_api.write(db,account,self.command,path,body)
            if result is not None:
                db.commit()
                self.send_json(200,result)
                return
            uid = self.user_id(db)
            if self.command == "PATCH" and path == "/api/profile":
                update_profile(db, body, uid)
            elif self.command == "PUT" and group_match:
                update_group(db, int(group_match.group(1)), body, uid)
            elif self.command == "POST" and path == "/api/notes":
                add_note(db, body, uid)
            elif self.command == "POST" and path == "/api/contacts":
                add_contact(db, body, uid)
            elif path.startswith("/api/office/"):
                result = write_office(db, uid, self.command, path, body)
            elif path.startswith("/api/school/"):
                result = write_school(db, self.command, path, body, uid)
            elif path.startswith("/api/workflow/"):
                result = write_workflow(db, uid, self.command, path, body)
            else:
                result = write_catalog(db, uid, self.command, path, body)
            if result is None:
                result = snapshot(db, uid)
        self.send_json(200, result)

    def dispatch(self):
        try:
            port = self.server.server_address[1]
            hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
            if port == 80:
                hosts.update({"localhost", "127.0.0.1"})
            if self.headers.get("Host") not in hosts:
                raise RequestError(403, "Используйте адрес localhost или 127.0.0.1.")
            path = unquote(urlsplit(self.path).path)
            if "\x00" in path or "\\" in path or ".." in path.split("/"):
                raise RequestError(400, "Недопустимый путь.")
            if self.command in {"GET", "HEAD"}:
                self.read(path)
            else:
                self.write(path)
        except RequestError as error:
            self.send_json(error.status, {"error": str(error), **error.details})
        except sqlite3.OperationalError as error:
            self.log_error("SQLite: %s", error)
            self.send_json(503, {"error": "Локальная база временно недоступна."})
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_GET = do_HEAD = do_PATCH = do_POST = do_PUT = dispatch


def same_instance(port, db_path):
    expected = {"instance": instance_id(db_path)}
    for attempt in range(8):
        try:
            with closing(HTTPConnection("127.0.0.1", port, timeout=0.4)) as probe:
                probe.request("GET", "/api/instance")
                response = probe.getresponse()
                return response.status == 200 and json.loads(response.read(256)) == expected
        except (ValueError, OSError, HTTPException):
            if attempt < 7:
                time.sleep(0.1)
    return False


def main():
    parser = argparse.ArgumentParser(description="Локальная копия кабинета")
    parser.add_argument("--port", type=int, default=8765, help="порт на 127.0.0.1")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="путь к локальной базе SQLite")
    parser.add_argument("--open-browser", action="store_true", help="открыть карточку в браузере после запуска")
    args = parser.parse_args()
    try:
        listener = CabinetServer(("127.0.0.1", args.port), LocalHandler)
    except OSError as error:
        occupied = error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in (10013, 10048)
        address = f"http://127.0.0.1:{args.port}/"
        if not occupied or not args.open_browser or not same_instance(args.port, args.db):
            raise
        webbrowser.open(address)
        return
    with listener as server:
        initialize(args.db)
        with closing(connect(args.db)) as db:
            auth.bootstrap(db,args.db)
        server.db_path = args.db
        server.app_paths = catalog_paths()
        address = f"http://127.0.0.1:{server.server_port}/"
        print(address, flush=True)
        if args.open_browser:
            Timer(0.2, webbrowser.open, args=(address,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, sqlite3.Error, ValueError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
