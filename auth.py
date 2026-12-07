"""Accounts and loopback sessions for the local school."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from http.cookies import SimpleCookie, CookieError
from pathlib import Path

from catalog import RequestError, check_fields, student_courses
from office import register_student
from staff import permissions

TTL = 12 * 3600
COOKIE = "gc_local_session"
ROLES = {"admin":"Администратор","manager":"Менеджер","student":"Ученик"}


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)


def put_account(db, login, password, role, uid=None):
    if not isinstance(login,str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",login) or len(login)>254:
        raise RequestError(422,"Укажите email для входа.")
    if not isinstance(password,str) or not 10 <= len(password) <= 256:
        raise RequestError(422,"Пароль должен содержать от 10 до 256 символов.")
    if not isinstance(role,str) or role not in ROLES or (role=="student") != (uid is not None):
        raise RequestError(422,"Проверьте роль и карточку ученика.")
    existing = db.execute("SELECT id,role,user_id FROM local_accounts WHERE login=?", (login,)).fetchone()
    if existing and (existing["role"],existing["user_id"]) != (role,uid):
        raise RequestError(409,"Этот адрес уже связан с другой учётной записью.")
    if uid is not None:
        if type(uid) is not int or not db.execute("""SELECT 1 FROM users WHERE id=? AND id NOT IN
                (SELECT duplicate_id FROM office_duplicates WHERE merged=1)""",(uid,)).fetchone():
            raise RequestError(422,"Выберите действующую карточку ученика.")
        if db.execute("SELECT 1 FROM local_accounts WHERE user_id=? AND login<>?",(uid,login)).fetchone():
            raise RequestError(409,"У ученика уже есть логин.")
    salt = secrets.token_bytes(16)
    db.execute("""INSERT INTO local_accounts(login,role,user_id,salt,password_hash) VALUES(?,?,?,?,?)
        ON CONFLICT(login) DO UPDATE SET salt=excluded.salt,password_hash=excluded.password_hash""",
        (login.lower(),role,uid,salt,derive(password,salt)))
    if existing:
        db.execute("DELETE FROM local_sessions WHERE account_id=?", (existing["id"],))


def bootstrap(db, path):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM local_accounts LIMIT 1").fetchone():
            return
        credentials = {}
        for role, name in (("admin","admin"),("manager","manager"),("student","student-a"),("student","student-b")):
            login = name+"@example.test"
            uid = None
            if role == "student":
                i = 1 if name=="student-a" else 2
                uid, _ = register_student(db,"Тестовый ученик "+str(i),login)
                title = "Практикум "+str(i)
                course = db.execute("INSERT INTO courses(title) VALUES(?)",(title,)).lastrowid
                lesson = db.execute("INSERT INTO lessons(course_id,title,body) VALUES(?,?,?)",
                    (course,"Вводное занятие "+str(i),"Материал тестового практикума "+str(i))).lastrowid
                db.execute("INSERT INTO lesson_permissions(user_id,lesson_id,manual) VALUES(?,?,1)",(uid,lesson))
            password = secrets.token_urlsafe(16)
            put_account(db,login,password,role,uid)
            credentials[name] = {"login":login,"password":password,"role":ROLES[role]}
        target=Path(path).with_suffix(".accounts.json")
        temp=target.with_name(target.name+"."+secrets.token_hex(6))
        with os.fdopen(os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w",encoding="utf-8") as file:
            json.dump(credentials,file,ensure_ascii=False,indent=2)
        os.replace(temp,target)


def cookie_digest(header):
    try:
        jar=SimpleCookie()
        jar.load(header or "")
        token=jar[COOKIE].value
    except (CookieError,KeyError):
        return None
    return hashlib.sha256(token.encode()).digest()


def identity(db, header):
    row=db.execute("""SELECT a.id,a.login,a.role,a.user_id,a.permissions FROM local_sessions s
        JOIN local_accounts a ON a.id=s.account_id WHERE s.digest=? AND s.expires>?""",
        (cookie_digest(header),int(time.time()))).fetchone()
    if not row:
        return None
    return dict(row, permissions=permissions(row["permissions"]) if row["role"] == "manager" else [])


def login(db, body, previous):
    check_fields(body, {"login","password"})
    name, password = body["login"], body["password"]
    if not isinstance(name,str) or len(name)>254 or not isinstance(password,str) or len(password)>256:
        raise RequestError(401,"Неверный логин или пароль.")
    row = db.execute("SELECT * FROM local_accounts WHERE login=?", (name.strip(),)).fetchone()
    candidate = derive(password, row["salt"] if row else bytes(16))
    if not row or not hmac.compare_digest(candidate,row["password_hash"]):
        raise RequestError(401,"Неверный логин или пароль.")
    token=secrets.token_urlsafe(32)
    now=int(time.time())
    db.execute("DELETE FROM local_sessions WHERE expires<=? OR digest=?", (now,cookie_digest(previous)))
    db.execute("INSERT INTO local_sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).digest(),row["id"],now+TTL))
    return f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={TTL}"


def student_data(db, uid):
    courses=student_courses(db,uid)
    answers=[dict(r) for r in db.execute("""SELECT a.title,json_extract(a.fields,'$.answer') AS answer,
        coalesce((SELECT detail FROM office_events e WHERE e.record_id=a.id AND e.user_id=a.owner_id
        AND action IN ('accept-answer','return-answer') ORDER BY id DESC LIMIT 1),'На проверке') status
        FROM office_records a WHERE owner_id=? AND section='answers' ORDER BY a.id DESC""",(uid,))]
    return {"courses":courses,"answers":answers}
