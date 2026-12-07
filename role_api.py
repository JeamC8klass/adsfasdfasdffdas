"""HTTP-facing operations shared by the role-specific workspaces."""
import re
from uuid import uuid4

import auth
import processes
import staff
from office import process_options, set_group_membership
from catalog import RequestError, check_fields, lookup, submit_answer
from workflow import change_task


def deny():
    raise RequestError(403,"Недостаточно прав для этого раздела.")


def target_student(db,value):
    lookup(db,"users",value)
    if db.execute("SELECT 1 FROM office_duplicates WHERE duplicate_id=? AND merged=1",(value,)).fetchone():
        raise RequestError(409,"Эта карточка объединена с другой.")
    return value


def read(db,account,path):
    role=account["role"]
    if path=="/api/session":
        return account
    if role=="student":
        if path!="/api/learn":
            deny()
        return auth.student_data(db,account["user_id"])
    rights = [name for name in staff.PERMISSIONS if staff.allowed(account, name)]
    if path == "/api/desk/designer":
        staff.require(account, "processes.design")
        return {"options": process_options(db), "templates": processes.template_options(db)}
    match = re.fullmatch(r"/api/desk/users/(\d{1,12})/(card|groups)",path)
    if match:
        staff.require(account, "users."+match[2])
        uid = target_student(db,int(match[1]))
        if match[2] == "card":
            return dict(db.execute("SELECT id,display_name,email,phone FROM users WHERE id=?", (uid,)).fetchone())
        return {"groups": [dict(row) for row in db.execute("""SELECT g.id,g.name, m.user_id IS NOT NULL AS member
            FROM user_groups g LEFT JOIN group_memberships m ON m.group_id=g.id AND m.user_id=? ORDER BY g.name""", (uid,))]}
    match=re.fullmatch(r"/api/desk/objects/(\d{1,12})",path)
    if match:
        staff.require(account, "processes.run", "processes.design")
        uid=target_student(db,int(match[1]))
        return {"order":[dict(r) for r in db.execute("SELECT id,number AS title FROM orders WHERE user_id=? ORDER BY id DESC",(uid,))],
                "purchase":[dict(r) for r in db.execute("""SELECT p.id,t.title FROM purchases p JOIN products t ON t.id=p.product_id
                    WHERE p.user_id=? ORDER BY p.id DESC""",(uid,))]}
    if path=="/api/desk":
        people=[dict(r) for r in db.execute("""SELECT id,display_name FROM users WHERE id NOT IN
            (SELECT duplicate_id FROM office_duplicates WHERE merged=1) ORDER BY display_name""")] if (
                "users.view" in rights or "processes.run" in rights or "processes.design" in rights) else []
        defs=[dict(r) for r in db.execute("""SELECT o.id,o.title,coalesce(json_extract(d.graph,'$.object'),'user') object_type
            ,coalesce(d.published,1) published FROM office_records o LEFT JOIN process_designs d
            ON d.process_id=o.id WHERE o.section='processes' AND (coalesce(d.published,1)=1 OR ?) ORDER BY o.title""",
            ("processes.design" in rights or "processes.history" in rights,))] if any(p.startswith("processes.") for p in rights) else []
        tasks=[dict(r) for r in db.execute("""SELECT t.id,t.user_id,t.title,t.status,u.display_name
            FROM crm_tasks t JOIN users u ON u.id=t.user_id ORDER BY t.id DESC""")] if "tasks.view" in rights else []
        return {"users":people,"processes":defs,"tasks":tasks,"permissions":rights}
    match=re.fullmatch(r"/api/processes/(\d{1,12})(/runs)?",path)
    if match:
        pid=int(match[1])
        staff.require(account, "processes.history" if match[2] else "processes.design")
        cfg = {} if match[2] else processes.design(db,pid)
        cfg["runs"] = []
        if "processes.history" in rights:
            cfg["runs"] = [processes.run_detail(db,r[0]) for r in db.execute(
                "SELECT id FROM process_runs WHERE process_id=? ORDER BY id DESC LIMIT 50",(pid,))]
        return cfg
    if role!="admin":
        deny()
    if path=="/api/accounts":
        return staff.accounts(db)
    return None


def write(db,account,method,path,body):
    role=account["role"]
    if role=="student":
        if method!="POST" or not re.fullmatch(r"/api/lessons/\d{1,9}/answer",path):
            deny()
        uid=account["user_id"]
        submit_answer(db,uid,int(path.split("/")[3]),body)
        return auth.student_data(db,uid)
    if method=="POST" and re.fullmatch(r"/api/processes/\d{1,12}/runs/\d{1,12}/stop",path):
        staff.require(account, "processes.stop")
        check_fields(body,set())
        _,_,_,pid,_,rid,_=path.split("/")
        return processes.cancel(db,int(pid),int(rid))
    match=re.fullmatch(r"/api/processes/(\d{1,12})(?:/(run|preview))?",path)
    if match:
        pid=int(match[1])
        op=match[2]
        if method=="PUT" and not op:
            staff.require(account, "processes.design")
            return processes.save_design(db,pid,body)
        if method=="POST" and op in ("run","preview"):
            staff.require(account, "processes.run" if op=="run" else "processes.design")
            check_fields(body,{"user_id","request_id"},{"object_id"})
            uid=target_student(db,body["user_id"])
            key=body["request_id"]
            if not isinstance(key,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{10,80}",key):
                raise RequestError(422,"Требуется идентификатор запуска.")
            if op=="preview":
                db.execute("SAVEPOINT preview")
                try:
                    rid=processes.launch(db,pid,uid,uuid4().hex,"preview",True,body.get("object_id"))
                    return processes.run_detail(db,rid)
                finally:
                    db.execute("ROLLBACK TO preview")
                    db.execute("RELEASE preview")
            rid=processes.launch(db,pid,uid,key,object_id=body.get("object_id"))
            if staff.allowed(account,"processes.history"):
                return processes.run_detail(db,rid)
            return dict(db.execute("SELECT id,status FROM process_runs WHERE id=?", (rid,)).fetchone())
        deny()
    group = re.fullmatch(r"/api/desk/users/(\d{1,12})/groups/(\d{1,12})", path)
    if method=="PUT" and group:
        staff.require(account, "users.groups")
        check_fields(body, {"member"})
        if type(body["member"]) is not bool:
            raise RequestError(422, "Выберите состояние участия в группе.")
        set_group_membership(db, target_student(db,int(group[1])), int(group[2]), body["member"])
        return {"saved": True}
    if method=="PATCH" and re.fullmatch(r"/api/desk/tasks/\d{1,12}",path):
        staff.require(account, "tasks.edit")
        tid=int(path.rsplit("/",1)[1])
        t=lookup(db,"crm_tasks",tid)
        change_task(db,t["user_id"],tid,body)
        return {"saved":True}
    if role!="admin":
        deny()
    match = re.fullmatch(r"/api/accounts/(\d{1,12})/permissions", path)
    if method=="PUT" and match:
        return staff.update(db,int(match[1]),body)
    if method=="POST" and path=="/api/accounts":
        check_fields(body,{"login","password","role"},{"user_id"})
        auth.put_account(db,body["login"],body["password"],body["role"],body.get("user_id"))
        return {"saved":True}
    return None
