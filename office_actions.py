"""Apply one local cabinet operation within the request's SQLite transaction."""
import secrets
import json
from datetime import date
from decimal import Decimal
import calendar

from office import balance, create_record, fail, log_event, record, register_student, set_group_membership, setting
from office_config import ACTIONS


def member(db, uid, kind, name, rid=None):
    return db.execute("INSERT OR IGNORE INTO office_members(user_id,kind,name,record_id) VALUES(?,?,?,?)",
                      (uid, kind, name, rid)).rowcount


def last_event(db, uid, rid, keys):
    marks = ",".join("?" for _ in keys)
    return db.execute(f"""SELECT action, detail, amount FROM office_events WHERE user_id=? AND record_id=?
        AND action IN ({marks}) ORDER BY id DESC LIMIT 1""", (uid,rid,*keys)).fetchone()


def simulate_delivery(db, uid, channel, recipient, message, rid=None):
    channels = {"VK":"vk","Telegram":"telegram","WhatsApp":"whatsapp","Instagram":"instagram","Max":"max","Viber":"viber"}
    if channel in channels:
        counts = db.execute("""SELECT count(*),sum(json_extract(fields,'$.enabled')='Включено')
            FROM office_records WHERE section=?""", (channels[channel],)).fetchone()
        if counts[0] and not counts[1]:
            fail("Все локальные подключения этого канала отключены.",409)
    subject = recipient + " · " + channel
    if channel == "Email":
        mail = setting(db, "mail-settings")
        if mail.get("sender") or mail.get("reply"):
            subject += " · От: " + " ".join(filter(None, (mail.get("sender"), mail.get("reply"))))
    log_event(db, uid, "outbox", subject, message, rid)


def merge_duplicate(db, uid, duplicate):
    # Only IDs explicitly created as local duplicates can reach this operation.
    db.execute("""INSERT OR IGNORE INTO group_memberships(user_id,group_id)
        SELECT ?,group_id FROM group_memberships WHERE user_id=?""", (uid, duplicate))
    db.execute("""INSERT OR IGNORE INTO profile_field_values(user_id, field_id, value_text)
        SELECT ?,field_id,value_text FROM profile_field_values WHERE user_id=?""", (uid,duplicate))
    for table in ("orders","purchases","profile_history","email_drafts","crm_tasks","contacts","office_events","office_coupons"):
        db.execute(f"UPDATE {table} SET user_id=? WHERE user_id=?", (uid,duplicate))
    db.execute("""INSERT OR IGNORE INTO office_members(user_id,kind,name,record_id)
        SELECT ?,kind,name,record_id FROM office_members WHERE user_id=?""", (uid,duplicate))
    db.execute("""INSERT INTO lesson_permissions(user_id,lesson_id,manual,skip_stop)
        SELECT ?,lesson_id,manual,skip_stop FROM lesson_permissions WHERE user_id=?
        ON CONFLICT(user_id,lesson_id) DO UPDATE SET manual=max(manual,excluded.manual),skip_stop=max(skip_stop,excluded.skip_stop)""",(uid,duplicate))
    db.execute("DELETE FROM local_sessions WHERE account_id IN (SELECT id FROM local_accounts WHERE user_id=?)",(duplicate,))
    db.execute("DELETE FROM local_accounts WHERE user_id=?",(duplicate,))
    db.execute("UPDATE process_runs SET status='cancelled',due=NULL WHERE user_id=? AND status='waiting'",(duplicate,))
    for link_table in ("group_memberships","profile_field_values","office_members","lesson_permissions"):
        db.execute(f"DELETE FROM {link_table} WHERE user_id=?", (duplicate,))
    db.execute("UPDATE office_records SET owner_id=? WHERE owner_id=?", (uid,duplicate))
    db.execute("UPDATE office_duplicates SET main_id=? WHERE main_id=? AND duplicate_id<>?", (uid,duplicate,uid))
    db.execute("UPDATE office_duplicates SET merged=1 WHERE duplicate_id=? AND main_id=?", (duplicate,uid))


def execute(db, uid, key, values):
    spec = ACTIONS[key]
    profile = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    rid = values.get("record")
    obj = None
    if rid:
        source = next(f["source"] for f in spec["fields"] if f["key"]=="record")
        obj = record(db, source, rid)
    name = obj["title"] if obj else ""
    cfg = obj["fields"] if obj else {}
    detail = values.get("comment","")
    amount = 0

    if key == "order-create":
        from catalog import create_order
        create_order(db,uid,{"product_id":values["product"],"amount_minor":int(Decimal(str(values["price"]))*100)})
        name = db.execute("SELECT title FROM products WHERE id=?", (values["product"],)).fetchone()[0]
    elif key in ("group-add","group-remove"):
        name = set_group_membership(db, uid, values["group"], key == "group-add")
    elif key.startswith("block-"):
        if cfg.get("hidden"):
            fail("Сначала восстановите виджет.",409)
        if key=="block-add":
            db.execute("INSERT INTO widget_blocks(widget_id,content) VALUES(?,?)",(rid,values["body"]))
        else:
            hidden = int(key=="block-hide")
            if not db.execute("UPDATE widget_blocks SET hidden=? WHERE id=? AND widget_id=? AND hidden<>?",
                              (hidden,values["block"],rid,hidden)).rowcount:
                fail("Выберите блок этого виджета в соответствующем состоянии.",409)
    elif key.startswith("widget-"):
        if key == "widget-copy":
            original = rid
            rid = create_record(db,"widgets",name+" (копия)",{k:v for k,v in cfg.items() if k!="hidden"})
            db.execute("""INSERT INTO widget_blocks(widget_id,content) SELECT ?,content FROM widget_blocks
                          WHERE widget_id=? AND hidden=0 ORDER BY id""",(rid,original))
        else:
            cfg["hidden"] = not cfg.get("hidden",False)
            db.execute("UPDATE office_records SET fields=?,version=version+1 WHERE id=?", (json.dumps(cfg,ensure_ascii=False),rid))
            detail = "В корзине" if cfg["hidden"] else "Восстановлен"
    elif key.startswith("lesson-"):
        lesson = values["lesson"]
        name = db.execute("SELECT title FROM lessons WHERE id=?", (lesson,)).fetchone()[0]
        if key == "lesson-revoke":
            if not db.execute("UPDATE lesson_permissions SET manual=0 WHERE user_id=? AND lesson_id=? AND manual=1",(uid,lesson)).rowcount:
                fail("Ручной доступ к этому уроку отсутствует.", 409)
        else:
            column = "manual" if key=="lesson-grant" else "skip_stop"
            db.execute(f"""INSERT INTO lesson_permissions(user_id,lesson_id,{column}) VALUES(?,?,1)
                ON CONFLICT(user_id,lesson_id) DO UPDATE SET {column}=1""", (uid,lesson))
    elif key in ("bonus-add","bonus-subtract"):
        amount = int(Decimal(str(values["amount"])) * 100) * (1 if key=="bonus-add" else -1)
        if balance(db,uid) + amount < 0:
            fail("На бонусном счёте недостаточно средств.", 409)
        name = f"{amount/100:g} ₽"
    elif key == "points":
        amount = values["amount"]
        detail = f"{amount} баллов"
    elif key == "discount":
        today = date.today().isoformat()
        if not cfg.get("start","") <= today <= cfg.get("end","9999"):
            fail("Промоакция не действует на эту дату.",409)
        if db.execute("SELECT count(*) FROM office_coupons WHERE promo_id=?", (rid,)).fetchone()[0] >= cfg["limit"]:
            fail("Все промокоды уже выданы.",409)
        detail = "GC-" + secrets.token_hex(6).upper()
        db.execute("INSERT INTO office_coupons(user_id,promo_id,code) VALUES(?,?,?)",(uid,rid,detail))
    elif key == "redeem":
        coupon = db.execute("SELECT * FROM office_coupons WHERE id=? AND user_id=? AND used=0", (values["coupon"],uid)).fetchone()
        if coupon is None:
            fail("Промокод уже погашен.",409)
        rid, name = coupon["promo_id"], coupon["code"]
        db.execute("UPDATE office_coupons SET used=1 WHERE id=?", (coupon["id"],))
    elif key in ("badge-add","diploma","chat-invite","enroll","study"):
        if key == "enroll":
            count = db.execute("SELECT count(*) FROM office_members WHERE kind='enroll' AND record_id=?", (rid,)).fetchone()[0]
            if count >= cfg["capacity"]:
                fail("Свободных мест в потоке нет.",409)
        if not member(db, uid, key, str(rid), rid):
            fail("Эта запись уже добавлена пользователю.",409)
    elif key == "badge-remove":
        if not db.execute("DELETE FROM office_members WHERE user_id=? AND kind='badge-add' AND record_id=?", (uid,rid)).rowcount:
            fail("У пользователя нет этого бейджика.",409)
    elif key == "extra":
        fid = values["field"]
        name = db.execute("SELECT label FROM profile_fields WHERE id=?", (fid,)).fetchone()[0]
        detail = values.get("value","")
        db.execute("""INSERT INTO profile_field_values VALUES(?,?,?)
            ON CONFLICT(user_id,field_id) DO UPDATE SET value_text=excluded.value_text""",(uid,fid,detail))
    elif key == "survey":
        if cfg.get("status") != "Активна":
            fail("Анкета закрыта для ответов.",409)
        detail = cfg["question"] + "\n" + values["answer"]
    elif key == "take-test":
        amount = int(cfg["correct"].strip().casefold() == values["answer"].strip().casefold())
        detail = cfg["question"] + "\n" + values["answer"] + (" · Верно" if amount else " · Неверно")
    elif key == "student-create":
        name = values["name"]
        _, created = register_student(db, name, values["email"], values.get("phone", ""))
        if not created:
            fail("Пользователь с таким адресом уже существует.", 409)
    elif key == "confirm-email":
        number = values["confirmation"]
        name = db.execute("SELECT email FROM signup_confirmations WHERE id=?", (number,)).fetchone()[0]
        db.execute("UPDATE signup_confirmations SET confirmed=1 WHERE id=?", (number,))
        signup = db.execute("SELECT name,phone FROM lesson_signups WHERE email=?", (name,)).fetchone()
        register_student(db, signup["name"], name, signup["phone"])
    elif key in ("partner-credit", "partner-payout"):
        amount = int(Decimal(str(values["amount"])) * 100)
        if key == "partner-payout":
            amount = -amount
            due = db.execute("""SELECT coalesce(sum(amount),0) FROM office_events WHERE record_id=?
                AND action IN ('partner-credit','partner-payout')""", (rid,)).fetchone()[0]
            if due + amount < 0:
                fail("Выплата превышает начисленное вознаграждение.", 409)
    elif key == "partner-enroll":
        if not member(db, uid, key, "partner"):
            fail("Пользователь уже является партнёром.",409)
        rid = create_record(db, "partners", profile["display_name"], {"email":profile["email"],"user_id":uid})
    elif key == "partner-link":
        if cfg.get("user_id")==uid:
            fail("Пользователь не может стать собственным партнёром.")
        db.execute("DELETE FROM office_members WHERE user_id=? AND kind=?", (uid,key))
        member(db,uid,key,str(rid),rid)
    elif key == "mail-create":
        name = values["title"]
        rid = create_record(db,"mailing-list",name,{k:v for k,v in values.items() if k!="title"})
    elif key == "mail-send":
        if profile["subscribe_status"] != "Все сообщения" or (cfg.get("category") == "Общие рассылки" and not profile["mail_general"]):
            fail("Настройки подписки пользователя исключают эту рассылку.", 409)
        template = record(db,"templates",cfg["template"])["fields"] if cfg.get("template") else {}
        detail = cfg.get("body") or template.get("body","")
        if not detail:
            fail("Рассылке требуется текст сообщения.")
        simulate_delivery(db,uid,cfg["channel"],profile["email"],detail,rid)
    elif key in ("partner-notify","staff-notify","message") or key.startswith(("send-","channel-")):
        if key.startswith("channel-") and cfg.get("enabled")!="Включено":
            fail("Это подключение отключено.",409)
        channel = values.get("channel") or spec.get("channel") or "Email"
        if key=="send-primary":
            channel = profile["main_transport"]
            if not channel or channel == "Автоматический выбор":
                channel = setting(db, "mail-settings").get("transport", "Email")
        recipient = cfg.get("email") if key=="partner-notify" else values.get("recipient") or profile["email"]
        detail = values["body"]
        name = channel + " · " + recipient
        simulate_delivery(db,uid,channel,recipient,detail,rid)
    elif key == "process":
        from processes import launch
        detail="Запуск №"+str(launch(db,rid,uid,object_id=values.get("order") or values.get("purchase")))
    elif key == "advance":
        stages = [s.strip() for s in cfg["stages"].splitlines() if s.strip()]
        last = last_event(db,uid,rid,[key])
        index = last["amount"] if last else 0
        if index >= len(stages):
            fail("Все этапы воронки пройдены.",409)
        detail, amount = stages[index], index+1
    elif key in ("webinar-start","webinar-join","webinar-end"):
        previous = db.execute("""SELECT action FROM office_events WHERE record_id=?
            AND action IN ('webinar-start','webinar-end') ORDER BY id DESC LIMIT 1""",(rid,)).fetchone()
        live = previous and previous["action"]=="webinar-start"
        if (key=="webinar-start" and live) or (key!="webinar-start" and not live):
            fail("Состояние вебинарной комнаты не допускает это действие.",409)
        if key=="webinar-join":
            if not member(db,uid,key,str(rid),rid):
                fail("Посещение уже зарегистрировано.",409)
    elif key in ("reply","chat-post","inbox-new"):
        if key=="chat-post" and not db.execute("SELECT 1 FROM office_members WHERE user_id=? AND kind='chat-invite' AND record_id=?",(uid,rid)).fetchone():
            fail("Сначала пригласите пользователя в чат.",409)
        if key=="reply" and cfg.get("status")=="Закрыто":
            fail("Обращение закрыто.",409)
        detail = values["body"]
        if key=="reply":
            simulate_delivery(db,uid,"Helpdesk",profile["email"],detail,rid)
    elif key in ("accept-answer","return-answer","event-done"):
        detail = {"accept-answer":"Принят","return-answer":"На доработке","event-done":"Проведено"}[key]
        if values.get("comment"):
            detail += " · " + values["comment"]
    elif key == "callback":
        name = values["method"] + " " + values["url"]
        detail = "Тестовый приёмник · HTTP 200"
    elif key in ("ad-visit","visit"):
        detail = values.get("source") or cfg["source"]
    elif key == "duplicate-new":
        name = values["name"]
        duplicate = db.execute("INSERT INTO users(display_name,email) VALUES(?,?)",(name,profile["email"])).lastrowid
        db.execute("INSERT INTO office_duplicates(duplicate_id,main_id) VALUES(?,?)",(duplicate,uid))
        db.execute("INSERT INTO profile_history(user_id,kind,text) VALUES(?,'registration',?)",(duplicate,"Создан тестовый дубль "+name))
    elif key == "merge":
        merge_duplicate(db,uid,values["duplicate"])
    elif key == "like":
        if not member(db,uid,key,"public"):
            db.execute("DELETE FROM office_members WHERE user_id=? AND kind=?",(uid,key))
            detail="Отметка снята"
        else:
            detail="Отметка добавлена"
    elif key == "bill":
        last = db.execute("SELECT detail FROM office_events WHERE action='bill' ORDER BY id DESC LIMIT 1").fetchone()
        base = max(date.today(),date.fromisoformat(last[0])) if last else date.today()
        month = base.month - 1 + int(values["months"])
        year, month = base.year + month//12, month%12 + 1
        detail = date(year,month,min(base.day,calendar.monthrange(year,month)[1])).isoformat()
    else:
        fail("Неизвестное действие.",404)
    label = spec["title"] + (" — " + name if name else "")
    log_event(db,uid,key,name or spec["title"],detail,rid,amount)
    db.execute("INSERT INTO profile_history(user_id,kind,text) VALUES(?,'operation',?)",
               (uid,label+(" · "+detail[:240] if detail else "")))
    return label + (" · "+detail[:160] if detail else "")
