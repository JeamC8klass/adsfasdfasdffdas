"""HTTP-facing operations shared by the role-specific workspaces."""
import re
from uuid import uuid4

import auth
import processes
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
    match=re.fullmatch(r"/api/desk/objects/(\d{1,12})",path)
    if match:
        uid=target_student(db,int(match[1]))
        return {"order":[dict(r) for r in db.execute("SELECT id,number AS title FROM orders WHERE user_id=? ORDER BY id DESC",(uid,))],
                "purchase":[dict(r) for r in db.execute("""SELECT p.id,t.title FROM purchases p JOIN products t ON t.id=p.product_id
                    WHERE p.user_id=? ORDER BY p.id DESC""",(uid,))]}
    if path=="/api/desk":
        people=[dict(r) for r in db.execute("""SELECT id,display_name FROM users WHERE id NOT IN
            (SELECT duplicate_id FROM office_duplicates WHERE merged=1) ORDER BY display_name""")]
        defs=[dict(r) for r in db.execute("""SELECT o.id,o.title,coalesce(json_extract(d.graph,'$.object'),'user') object_type
            FROM office_records o LEFT JOIN process_designs d
            ON d.process_id=o.id WHERE o.section='processes' AND coalesce(d.published,1)=1 ORDER BY o.title""")]
        tasks=[dict(r) for r in db.execute("""SELECT t.id,t.user_id,t.title,t.status,u.display_name
            FROM crm_tasks t JOIN users u ON u.id=t.user_id ORDER BY t.id DESC""")]
        return {"users":people,"processes":defs,"tasks":tasks}
    if role!="admin":
        deny()
    if path=="/api/accounts":
        return {"accounts":[dict(r) for r in db.execute("SELECT id,login,role,user_id FROM local_accounts ORDER BY id")]}
    match=re.fullmatch(r"/api/processes/(\d{1,12})",path)
    if match:
        pid=int(match[1])
        cfg=processes.design(db,pid)
        cfg["runs"]=[processes.run_detail(db,r[0]) for r in db.execute(
            "SELECT id FROM process_runs WHERE process_id=? ORDER BY id DESC LIMIT 50",(pid,))]
        return cfg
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
        if role!="admin": deny()
        check_fields(body,set())
        _,_,_,pid,_,rid,_=path.split("/")
        changed=db.execute("UPDATE process_runs SET status='cancelled',due=NULL WHERE id=? AND process_id=? AND status='waiting'",(int(rid),int(pid)))
        if not changed.rowcount:raise RequestError(409,"Этот запуск уже не ожидает продолжения.")
        return processes.run_detail(db,int(rid))
    match=re.fullmatch(r"/api/processes/(\d{1,12})(?:/(run|preview))?",path)
    if match:
        pid=int(match[1])
        op=match[2]
        if method=="PUT" and not op and role=="admin":
            return processes.save_design(db,pid,body)
        if method=="POST" and (op=="run" or (op=="preview" and role=="admin")):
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
            return processes.run_detail(db,rid)
        deny()
    if method=="PATCH" and re.fullmatch(r"/api/desk/tasks/\d{1,12}",path):
        tid=int(path.rsplit("/",1)[1])
        t=lookup(db,"crm_tasks",tid)
        change_task(db,t["user_id"],tid,body)
        return {"saved":True}
    if role!="admin":
        deny()
    if method=="POST" and path=="/api/accounts":
        check_fields(body,{"login","password","role"},{"user_id"})
        auth.put_account(db,body["login"],body["password"],body["role"],body.get("user_id"))
        return {"saved":True}
    return None
