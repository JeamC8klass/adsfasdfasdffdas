"""Versioned, transactional process graphs for local school events."""
import json
import re
import time
from uuid import uuid4

from catalog import RequestError, check_fields, enrolled_courses, lookup
from office import record, set_group_membership

TRIGGERS = {"user":{"manual","registered","order-created","paid","purchased","answer"},
            "order":{"manual","order-created","paid"}, "purchase":{"manual","purchased"}}
TYPES = {"task","message","add-group","remove-group","grant-lesson","order-status","purchase-access","condition","delay","wait","end"}
LABELS = {"task":"Создана задача","message":"Сообщение в журнале доставки","add-group":"Добавлен в группу",
          "remove-group":"Исключён из группы","grant-lesson":"Выдан доступ к уроку","end":"Завершён"}
TYPES.add("subprocess")
OUTCOMES = {"neutral": "Нейтральное", "positive": "Положительное", "negative": "Отрицательное"}
IDENT = re.compile(r"[a-zA-Z0-9_-]{1,48}")


def legacy_graph(row):
    cfg = row["fields"]
    kind = {"Добавить в группу":"add-group","Отправить сообщение":"message"}.get(cfg.get("step"),"task")
    value = cfg.get("group") if kind=="add-group" else cfg.get("body") or row["title"]
    return {"start":"n1","nodes":[{"id":"n1","type":kind,"value":value,"next":"n2"},{"id":"n2","type":"end"}]}


def design(db, pid):
    rec=record(db,"processes",pid)
    row=db.execute("SELECT * FROM process_designs WHERE process_id=?",(pid,)).fetchone()
    if row:
        return dict(row,graph=json.loads(row["graph"]),published=bool(row["published"]))
    return {"process_id":pid,"version":0,"trigger":"manual","published":True,"graph":legacy_graph(rec)}


def validate_graph(db, graph):
    if not isinstance(graph,dict) or not isinstance(graph.get("nodes"),list) or not 1<=len(graph["nodes"])<=80:
        raise RequestError(422,"Схема должна содержать от 1 до 80 блоков.")
    obj=graph.get("object","user")
    if not isinstance(obj,str) or obj not in TRIGGERS:
        raise RequestError(422,"Выберите тип объекта процесса.")
    nodes={}
    for n in graph["nodes"]:
        if not isinstance(n,dict) or not isinstance(n.get("id"),str) or not IDENT.fullmatch(n["id"]) or n["id"] in nodes:
            raise RequestError(422,"У каждого блока должен быть уникальный номер.")
        kind=n.get("type")
        if not isinstance(kind,str) or kind not in TYPES:
            raise RequestError(422,"Выберите тип блока.")
        for axis in ("x","y"):
            if axis in n and (type(n[axis]) is not int or not 0<=n[axis]<=6000):
                raise RequestError(422,"Проверьте положение блока на схеме.")
        nodes[n["id"]]=n
        value=n.get("value")
        if kind == "end":
            if n.get("outcome", "neutral") not in tuple(OUTCOMES) or not isinstance(n.get("title", ""), str) or len(n.get("title", "")) > 100:
                raise RequestError(422, "Проверьте название и результат завершения.")
        if kind == "subprocess":
            if type(value) is not int or not 1 <= value < 2**63 or not isinstance(n.get("exits"), dict) or not n["exits"]:
                raise RequestError(422, "Выберите подпроцесс и соедините его выходы.")
        if kind in ("task","message") and (not isinstance(value,str) or not value.strip() or len(value)>(240 if kind=="task" else 4000)):
            raise RequestError(422,"Заполните текст операции допустимой длины.")
        if kind in ("add-group","remove-group","grant-lesson"):
            lookup(db,"lessons" if kind=="grant-lesson" else "user_groups",value)
        if kind in ("condition","wait"):
            allowed=["group","course"]
            if obj=="order": allowed.extend(["product","order-status"])
            if obj=="purchase": allowed.extend(["product","active"])
            field=n.get("field")
            if field not in allowed:
                raise RequestError(422,"Выберите условие для объекта процесса.")
            if field in ("group","course","product"):
                lookup(db,{"group":"user_groups","course":"courses","product":"products"}[field],value)
            elif field=="order-status" and value not in ("Новый","Отменен","Завершен"):
                raise RequestError(422,"Выберите статус заказа.")
            elif field=="active" and value not in ("Да","Нет"):
                raise RequestError(422,"Выберите состояние покупки.")
        if kind=="order-status" and (obj!="order" or value not in ("Новый","Отменен","Завершен")):
            raise RequestError(422,"Эта операция требует заказа и его нового статуса.")
        if kind=="purchase-access" and (obj!="purchase" or value not in ("Открыть","Закрыть")):
            raise RequestError(422,"Эта операция требует покупки и состояния доступа.")
        if kind=="delay" and (type(value) is not int or not 1<=value<=31536000):
            raise RequestError(422,"Задержка задаётся в секундах от 1 до 31536000.")
    if graph.get("group") is not None:
        lookup(db,"user_groups",graph["group"])
    visited=set()
    def visit(key, path):
        if not isinstance(key,str) or key not in nodes:
            raise RequestError(422,"Укажите существующий блок для каждого перехода.")
        if key in path:
            raise RequestError(422,"Обнаружен переход по кругу.")
        if key in visited:
            return
        n=nodes[key]
        for target in destinations(n):
            visit(target,path|{key})
        visited.add(key)
    visit(graph.get("start"),set())
    if len(visited)!=len(nodes):
        raise RequestError(422,"Соедините все блоки с началом схемы.")


def destinations(node):
    if node["type"] == "subprocess":
        return node["exits"].values()
    if node["type"] == "condition":
        return (node.get("yes"), node.get("no"))
    return () if node["type"] == "end" else (node.get("next"),)


def finishes(graph):
    return [{"id": n["id"], "title": n.get("title") or n["id"], "outcome": n.get("outcome", "neutral")}
            for n in graph["nodes"] if n["type"] == "end"]


def template_options(db):
    result = []
    for row in db.execute("""SELECT o.id,o.title,d.graph FROM process_designs d JOIN office_records o ON o.id=d.process_id
                             WHERE d.published=0 AND d.trigger='manual' ORDER BY o.title"""):
        graph = json.loads(row["graph"])
        if not graph.get("group"):
            result.append({"id": row["id"], "title": row["title"], "object": graph.get("object", "user"),
                           "finishes": finishes(graph)})
    return result


def subplans(db, root, candidate=None):
    """Freeze each referenced version once, with a bound on the expanded call tree."""
    plans = {}
    calls = 0

    def visit(model, ancestors):
        nonlocal calls
        graph = model["graph"]
        for node in graph["nodes"]:
            if node["type"] != "subprocess":
                continue
            pid = node["value"]
            calls += 1
            if pid in ancestors:
                raise RequestError(422, "Обнаружена циклическая ссылка между процессами.")
            if len(ancestors) >= 8 or calls > 128:
                raise RequestError(422, "Схема превышает 8 уровней вложенности или 128 вызовов.")
            key = str(pid)
            if key not in plans:
                plans[key] = candidate if candidate and candidate["process_id"] == pid else design(db, pid)
            child = plans[key]
            child_graph = child["graph"]
            if child["published"] or child["trigger"] != "manual" or child_graph.get("group"):
                raise RequestError(422, "Подпроцесс №%d должен быть отключён, с ручным запуском и без входного условия." % pid)
            if child_graph.get("object", "user") not in ("user", graph.get("object", "user")):
                raise RequestError(422, "Несовместимый тип объекта подпроцесса №%d." % pid)
            if set(node["exits"]) != {f["id"] for f in finishes(child_graph)}:
                raise RequestError(422, "Выходы в процессе №%d должны соответствовать завершениям подпроцесса №%d." % (model["process_id"], pid))
            visit(child, ancestors | {pid})

    visit(root, {root["process_id"]})
    return plans


def save_design(db,pid,body):
    check_fields(body,{"graph","published","trigger","version"})
    old=design(db,pid)
    if type(body["version"]) is not int or body["version"]!=old["version"]:
        raise RequestError(409,"Схему уже изменили. Откройте свежую версию.")
    validate_graph(db,body["graph"])
    if not isinstance(body["trigger"],str) or body["trigger"] not in TRIGGERS[body["graph"].get("object","user")] or type(body["published"]) is not bool:
        raise RequestError(422,"Проверьте параметры запуска.")
    candidate = dict(body, process_id=pid)
    subplans(db, candidate)
    # A template can be shared. Validate its callers before replacing their dependency.
    for row in db.execute("""SELECT process_id FROM process_designs WHERE process_id<>? AND EXISTS
            (SELECT 1 FROM json_each(graph,'$.nodes') WHERE json_extract(value,'$.type')='subprocess')""", (pid,)):
        subplans(db, design(db, row[0]), candidate)
    db.execute("""INSERT INTO process_designs VALUES(?,?,?,?,?)
        ON CONFLICT(process_id) DO UPDATE SET version=excluded.version,trigger=excluded.trigger,
        published=excluded.published,graph=excluded.graph""",(pid,old["version"]+1,body["trigger"],body["published"],json.dumps(body["graph"])))
    return design(db,pid)


def in_group(db,uid,gid):
    return bool(db.execute("SELECT 1 FROM group_memberships WHERE user_id=? AND group_id=?",(uid,gid)).fetchone())


def condition(db,run,node):
    uid=run["user_id"]
    obj=json.loads(run["graph"]).get("object","user")
    if node["field"]=="product":
        table="orders" if obj=="order" else "purchases"
        return lookup(db,table,run["object_id"])["product_id"]==node["value"]
    if node["field"]=="order-status":
        return lookup(db,"orders",run["object_id"])["status"]==node["value"]
    if node["field"]=="active":
        active=db.execute("SELECT 1 FROM active_training_purchases WHERE purchase_id=?",(run["object_id"],)).fetchone()
        return bool(active)==(node["value"]=="Да")
    if node["field"]=="group":
        return in_group(db,uid,node["value"])
    return any(c["id"]==node["value"] for c in enrolled_courses(db,uid))


def step(db,run,node,now,preview):
    uid, kind, value=run["user_id"],node["type"],node.get("value")
    nxt, due, detail = node.get("next"), None, LABELS.get(kind,"")
    if kind=="task":
        db.execute("INSERT INTO crm_tasks(user_id,title,details) VALUES(?,?,?)",(uid,value,"Процесс №"+str(run["process_id"])))
    elif kind=="message":
        from office_actions import simulate_delivery
        address=db.execute("SELECT email FROM users WHERE id=?",(uid,)).fetchone()[0]
        simulate_delivery(db,uid,"Email",address,value,run["process_id"])
    elif kind in ("add-group","remove-group"):
        set_group_membership(db,uid,value,kind=="add-group")
    elif kind=="grant-lesson":
        db.execute("""INSERT INTO lesson_permissions(user_id,lesson_id,manual) VALUES(?,?,1)
            ON CONFLICT(user_id,lesson_id) DO UPDATE SET manual=1""",(uid,value))
    elif kind=="order-status":
        from catalog import change_order
        change_order(db,uid,run["object_id"],{"status":value})
        detail="Статус заказа · "+value
    elif kind=="purchase-access":
        db.execute("UPDATE purchases SET training_access_disabled=? WHERE id=? AND user_id=?",(int(value=="Закрыть"),run["object_id"],uid))
        detail="Доступ по покупке · "+value
    elif kind=="condition":
        passed=condition(db,run,node)
        nxt,detail=(node["yes"],"Да") if passed else (node["no"],"Нет")
    elif kind=="delay":
        due,detail=(None if preview else now+value),"Задержка, сек. "+str(value)
    elif kind=="wait":
        passed=condition(db,run,node)
        if not passed:
            return node["id"],now+3,"Ожидание условия"
        detail="Условие выполнено"
    return nxt,due,detail


def subprocess_step(db, run, node, now, preview):
    child = db.execute("SELECT id,status,finish_node,error FROM process_runs WHERE parent_run_id=? AND parent_node=?",
                       (run["id"], node["id"])).fetchone()
    if child is None:
        root_id = run["root_run_id"] or run["id"]
        plans = db.execute("SELECT subplans FROM process_runs WHERE id=?", (root_id,)).fetchone()[0]
        model = json.loads(plans)[str(node["value"])]
        obj = run["user_id"] if model["graph"].get("object", "user") == "user" else run["object_id"]
        child_id = insert_run(db, model, run["user_id"], obj, "subprocess",
                              "subprocess:%d:%s" % (run["id"], node["id"]), now,
                              parent=run["id"], node=node["id"], root=root_id)
        advance(db, child_id, now, preview)
        child = db.execute("SELECT id,status,finish_node,error FROM process_runs WHERE id=?", (child_id,)).fetchone()
    label = "Подпроцесс №%d · запуск №%d" % (node["value"], child["id"])
    if child["status"] in ("failed", "cancelled"):
        raise RequestError(409, label + " · " + (child["error"] or "Остановлен"))
    if child["status"] == "done":
        finish = child["finish_node"]
        return node["exits"][finish], None, label + " · завершение " + finish
    return node["id"], None, label + " · ожидание"


def wake_parent(db, run, now):
    db.execute("""UPDATE process_runs SET due=? WHERE id=? AND status='waiting' AND cursor=?""",
               (now, run["parent_run_id"], run["parent_node"]))


def advance(db,rid,now,preview=False):
    run=db.execute("SELECT * FROM process_runs WHERE id=?",(rid,)).fetchone()
    nodes={n["id"]:n for n in json.loads(run["graph"])["nodes"]}
    cursor=run["cursor"]
    while cursor:
        n=nodes[cursor]
        try:
            if n["type"] == "subprocess":
                nxt,due,detail = subprocess_step(db,run,n,now,preview)
            else:
                nxt,due,detail=step(db,run,n,now,preview)
        except RequestError as error:
            db.execute("UPDATE process_runs SET status='failed',error=?,due=NULL WHERE id=?",(str(error),rid))
            wake_parent(db, run, now)
            return
        repeated_wait = n["type"]=="wait" and due is not None and db.execute(
            "SELECT 1 FROM process_steps WHERE run_id=? AND node=? AND result='Ожидание условия'",(rid,cursor)).fetchone()
        if not repeated_wait:
            db.execute("INSERT INTO process_steps(run_id,node,result,occurred) VALUES(?,?,?,?)",(rid,cursor,detail,now))
        waiting = due is not None or (n["type"] == "subprocess" and nxt == cursor)
        status="waiting" if waiting else "running" if nxt else "done"
        db.execute("UPDATE process_runs SET cursor=?,due=?,status=?,finish_node=? WHERE id=?",
                   (nxt,due,status,cursor if status=="done" else None,rid))
        if status == "done":
            wake_parent(db, run, now)
        if waiting:
            break
        cursor=nxt


def insert_run(db, model, uid, obj, source, key, now, plans=None, parent=None, node=None, root=None):
    graph = model["graph"]
    return db.execute("""INSERT INTO process_runs(process_id,user_id,source,event_key,version,graph,object_id,cursor,
        status,created,parent_run_id,parent_node,root_run_id,subplans) VALUES(?,?,?,?,?,?,?,?,'running',?,?,?,?,?)""",
        (model["process_id"], uid, source, key, model["version"], json.dumps(graph), obj, graph["start"],
         now, parent, node, root, json.dumps(plans or {}))).lastrowid


def launch(db,pid,uid,key=None,source="manual",preview=False,object_id=None):
    key=source+":"+(key or uuid4().hex)
    prior=db.execute("SELECT id,object_id,graph FROM process_runs WHERE process_id=? AND user_id=? AND event_key=?",(pid,uid,key)).fetchone()
    if prior:
        if json.loads(prior["graph"]).get("object","user")!="user" and prior["object_id"]!=object_id:
            raise RequestError(409,"Номер запуска связан с другим объектом.")
        return prior["id"]
    model=design(db,pid)
    if not model["published"] and not preview:
        raise RequestError(409,"Сначала включите процесс в конструкторе.")
    graph=model["graph"]
    if graph.get("group") and not in_group(db,uid,graph["group"]):
        raise RequestError(409,"Ученик не подходит под входное условие.")
    obj=graph.get("object","user")
    if obj=="user":
        object_id=uid
    else:
        row=lookup(db,"orders" if obj=="order" else "purchases",object_id)
        if row["user_id"]!=uid:
            raise RequestError(422,"Выберите объект текущего ученика.")
    now=int(time.time())
    rid = insert_run(db, model, uid, object_id, source, key, now, subplans(db, model))
    advance(db, rid, now, preview)
    return rid


def run_detail(db,rid):
    r=db.execute("""SELECT id,process_id,user_id,source,status,due,error,version,created,object_id,parent_run_id,parent_node,finish_node,graph,
        coalesce(json_extract(graph,'$.object'),'user') object_type FROM process_runs WHERE id=?""",(rid,)).fetchone()
    info = dict(r)
    graph = json.loads(info.pop("graph"))
    info["finish"] = next((f for f in finishes(graph) if f["id"] == info["finish_node"]), None)
    return dict(info, steps=[dict(s) for s in db.execute("SELECT node,result,occurred FROM process_steps WHERE run_id=? ORDER BY id",(rid,))],
                children=[run_detail(db, child[0]) for child in db.execute(
                    "SELECT id FROM process_runs WHERE parent_run_id=? ORDER BY id", (rid,))])


def cancel(db, pid, rid):
    run = db.execute("SELECT * FROM process_runs WHERE id=? AND process_id=? AND status='waiting'", (rid,pid)).fetchone()
    if not run:
        raise RequestError(409, "Этот запуск уже не ожидает продолжения.")
    db.execute("""WITH RECURSIVE tree(id) AS (SELECT ? UNION ALL SELECT r.id FROM process_runs r JOIN tree t ON r.parent_run_id=t.id)
                  UPDATE process_runs SET status='cancelled',due=NULL WHERE id IN (SELECT id FROM tree) AND status='waiting'""", (rid,))
    wake_parent(db, run, int(time.time()))
    return run_detail(db,rid)


def event(db,trigger,uid,event_id):
    for row in db.execute("SELECT process_id,graph FROM process_designs WHERE published=1 AND trigger=? ORDER BY process_id",(trigger,)).fetchall():
        gid=json.loads(row["graph"]).get("group")
        if not gid or in_group(db,uid,gid):
            launch(db,row["process_id"],uid,str(event_id),trigger,object_id=event_id)


def tick(db):
    now=int(time.time())
    ready="""SELECT r.id FROM process_runs r LEFT JOIN process_runs root ON root.id=r.root_run_id
        LEFT JOIN process_designs d ON d.process_id=coalesce(root.process_id,r.process_id)
        WHERE r.status='waiting' AND r.due<=? AND coalesce(d.published,1)=1 ORDER BY r.due,r.id"""
    if not db.execute(ready+" LIMIT 1",(now,)).fetchone():
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        for r in db.execute(ready+" LIMIT 40",(now,)).fetchall():
            advance(db,r[0],now)
