import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.cookiejar import CookieJar
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request
from uuid import uuid4

import auth
import processes
import server
from catalog import RequestError, write_catalog
from office import register_student, set_group_membership, write_office
from role_api import write as role_write


class QuietHandler(server.LocalHandler):
    def log_message(self, *args):
        pass


class AccessTests(unittest.TestCase):
    def setUp(self):
        loc=tempfile.TemporaryDirectory()
        self.addCleanup(loc.cleanup)
        self.path=Path(loc.name)/"test.db"
        server.initialize(self.path)
        self.db=server.connect(self.path)
        self.addCleanup(self.db.close)
        auth.bootstrap(self.db,self.path)
        self.accounts=json.loads(self.path.with_suffix(".accounts.json").read_text(encoding="utf-8"))
        self.pid=self.db.execute("SELECT min(id) FROM office_records WHERE section='processes'").fetchone()[0]

    def model(self,nodes,trigger="manual",published=True):
        return processes.save_design(self.db,self.pid,{"version":processes.design(self.db,self.pid)["version"],
            "graph":{"start":nodes[0]["id"],"nodes":nodes},"trigger":trigger,"published":published})

    def test_role_boundaries_and_session_lifecycle(self):
        http=server.CabinetServer(("127.0.0.1",0),QuietHandler)
        http.db_path=self.path
        http.app_paths=server.catalog_paths()
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        def client(name=None):
            user=build_opener(HTTPCookieProcessor(CookieJar()))
            def call(path,method="GET",data=None,headers=None):
                req=Request(f"http://127.0.0.1:{http.server_port}"+path,method=method,
                    data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json",**(headers or {})})
                try:
                    with user.open(req) as res:return res.status,json.load(res)
                except HTTPError as err:
                    with err:return err.code,json.load(err)
            if name:
                cred=self.accounts[name]
                self.assertEqual(call("/api/login","POST",{"login":cred["login"],"password":cred["password"]})[0],200)
            return call
        anonymous=client()
        self.assertEqual(anonymous("/api/catalog")[0],401)
        self.assertEqual(anonymous("/api/login","POST",{"login":"admin@example.test","password":"ошибка"})[0],401)
        a,b,manager,admin=(client(k) for k in ("student-a","student-b","manager","admin"))
        aa=a("/api/learn")[1];bb=b("/api/learn")[1]
        self.assertEqual([c["title"] for c in aa["courses"]],["Практикум 1"])
        self.assertEqual([c["title"] for c in bb["courses"]],["Практикум 2"])
        self.assertEqual(a("/api/learn",headers={"X-Local-User":"1"})[1],aa)
        for endpoint in ("/api/profile","/api/catalog","/api/office","/api/desk","/api/accounts",f"/api/processes/{self.pid}"):
            self.assertEqual(a(endpoint)[0],403,endpoint)
        for call in (a,manager):
            self.assertEqual(call("/api/accounts","POST",{})[0],403)
            self.assertEqual(call(f"/api/processes/{self.pid}","PUT",{})[0],403)
        own=aa["courses"][0]["lessons"][0]["id"];other=bb["courses"][0]["lessons"][0]["id"]
        payload={"answer":"Решение А","request_id":uuid4().hex}
        self.assertEqual(a(f"/api/lessons/{other}/answer","POST",payload)[0],409)
        self.assertEqual(a(f"/api/lessons/{own}/answer","POST",payload)[1]["answers"][0]["answer"],"Решение А")
        self.assertEqual(b("/api/learn")[1]["answers"],[])
        uid=b("/api/session")[1]["user_id"]
        body={"user_id":uid,"request_id":uuid4().hex}
        self.assertEqual(a(f"/api/processes/{self.pid}/run","POST",body)[0],403)
        self.assertEqual(manager(f"/api/processes/{self.pid}/run","POST",body)[1]["status"],"done")
        self.assertEqual(admin("/api/accounts")[0],200)
        a("/api/logout","POST",{})
        self.assertEqual(a("/api/learn")[0],401)
        self.assertEqual(b("/api/learn")[0],200)

    def test_employee_grants_are_individual_and_live(self):
        from role_api import read as role_read
        with self.db:
            auth.put_account(self.db,"observer@example.test","test-pass-12345","manager")
            def session(name,password):
                return auth.login(self.db,{"login":name,"password":password},None).split(";",1)[0]
            observer=session("observer@example.test","test-pass-12345")
            original=session(self.accounts["manager"]["login"],self.accounts["manager"]["password"])
            admin={"role":"admin"}
            account=lambda cookie: auth.identity(self.db,cookie)
            aid=account(observer)["id"]
            settings=f"/api/accounts/{aid}/permissions"
            values={"permissions":["tasks.view","processes.history"],"version":0}
            role_write(self.db,admin,"PUT",settings,values)
            self.assertEqual(set(role_read(self.db,account(observer),"/api/desk")["permissions"]),set(values["permissions"]))
            self.assertIn("processes.run",account(original)["permissions"])
            for path in ("/api/desk/objects/1","/api/desk/users/1/card","/api/desk/designer","/api/accounts"):
                with self.assertRaises(RequestError) as err:
                    role_read(self.db,account(observer),path)
                self.assertEqual(err.exception.status,403)
            with self.assertRaises(RequestError) as err:
                role_write(self.db,account(observer),"PUT",settings,values)
            self.assertEqual(err.exception.status,403)
            with self.assertRaises(RequestError) as err:
                role_write(self.db,admin,"PUT",settings,values)
            self.assertEqual(err.exception.status,409)
            role_write(self.db,admin,"PUT",settings,{"version":1,"permissions":[]})
            self.assertEqual(role_read(self.db,account(observer),"/api/desk"),
                             {"users":[],"processes":[],"tasks":[],"permissions":[]})
            with self.assertRaises(RequestError) as err:
                role_read(self.db,account(observer),f"/api/processes/{self.pid}/runs")
            self.assertEqual(err.exception.status,403)

    def test_branch_wait_retry_snapshot_and_preview(self):
        group=1
        nodes=[{"id":"c","type":"condition","field":"group","value":group,"yes":"m","no":"a"},
               {"id":"a","type":"add-group","value":group,"next":"d"},
               {"id":"d","type":"delay","value":2,"next":"w"},
               {"id":"w","type":"wait","field":"group","value":2,"next":"t"},
               {"id":"t","type":"task","value":"Задача после ожидания","next":"e"},
               {"id":"m","type":"message","value":"В группе","next":"e"},{"id":"e","type":"end"}]
        uid=self.db.execute("SELECT user_id FROM local_accounts WHERE login='student-a@example.test'").fetchone()[0]
        with self.db:
            self.model(nodes)
            account={"role":"admin"}
            dry=role_write(self.db,account,"POST",f"/api/processes/{self.pid}/preview",{"request_id":uuid4().hex,"user_id":uid})
            self.assertEqual(dry["status"],"waiting")
            self.assertFalse(processes.in_group(self.db,uid,group))
            self.assertEqual(self.db.execute("SELECT count(*) FROM process_runs").fetchone()[0],0)
            rid=processes.launch(self.db,self.pid,uid,"same-operation")
            self.assertEqual(processes.launch(self.db,self.pid,uid,"same-operation"),rid)
            self.assertTrue(processes.in_group(self.db,uid,1))
            old=self.model([{"id":"done","type":"end"}])["version"]
            self.assertEqual(old,2)
        with closing(server.connect(self.path)) as reopened:
            with patch("processes.time.time",return_value=time.time()+10):
                processes.tick(reopened)
                self.assertEqual(processes.run_detail(reopened,rid)["status"],"waiting")
            with reopened:set_group_membership(reopened,uid,2,True)
            with patch("processes.time.time",return_value=time.time()+20):
                processes.tick(reopened);processes.tick(reopened)
            self.assertEqual(processes.run_detail(reopened,rid)["status"],"done")
            self.assertEqual(reopened.execute("SELECT count(*) FROM crm_tasks WHERE title='Задача после ожидания' AND user_id=?",(uid,)).fetchone()[0],1)
        with self.db:
            self.model(nodes)
            rid=processes.launch(self.db,self.pid,uid)
            detail=processes.run_detail(self.db,rid)
            self.assertEqual([s["result"] for s in detail["steps"]],["Да","Сообщение в журнале доставки","Завершён"])
            with self.assertRaises(RequestError):
                self.model([{"id":"c","type":"delay","value":3,"next":"c"}])

    def test_order_and_purchase_objects(self):
        uid=1
        def configure(object_type,trigger,nodes):
            return processes.save_design(self.db,self.pid,{"version":processes.design(self.db,self.pid)["version"],
                "graph":{"object":object_type,"start":nodes[0]["id"],"nodes":nodes},"trigger":trigger,"published":True})
        with self.db:
            configure("order","order-created",[
                {"id":"check","type":"condition","field":"order-status","value":"Новый","yes":"pay","no":"end"},
                {"id":"pay","type":"order-status","value":"Завершен","next":"end"},{"id":"end","type":"end"}])
            write_catalog(self.db,uid,"POST","/api/orders",{"product_id":1,"amount_minor":4200})
            order=self.db.execute("SELECT id,status FROM orders ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(order["status"],"Завершен")
            old=processes.run_detail(self.db,self.db.execute("SELECT max(id) FROM process_runs").fetchone()[0])
            self.assertEqual((old["object_type"],old["object_id"]),("order",order["id"]))
            configure("purchase","purchased",[
                {"id":"disable","type":"purchase-access","value":"Закрыть","next":"end"},{"id":"end","type":"end"}])
            write_catalog(self.db,uid,"POST","/api/orders",{"product_id":1,"amount_minor":7100})
            oid=self.db.execute("SELECT max(id) FROM orders").fetchone()[0]
            write_catalog(self.db,uid,"PATCH",f"/api/orders/{oid}",{"status":"Завершен"})
            last=processes.run_detail(self.db,self.db.execute("SELECT max(id) FROM process_runs").fetchone()[0])
            self.assertEqual(last["object_type"],"purchase")
            self.assertTrue(self.db.execute("SELECT training_access_disabled FROM purchases WHERE id=?",(last["object_id"],)).fetchone()[0])
            with self.assertRaises(RequestError):
                processes.launch(self.db,self.pid,2,object_id=last["object_id"])

    def test_automatic_entry_events(self):
        nodes=[{"id":"t","type":"task","value":"По событию","next":"e"},{"id":"e","type":"end"}]
        with self.db:
            self.model(nodes,"registered")
            uid,_=register_student(self.db,"Тест","flow@example.test")
            register_student(self.db,"Тест","flow@example.test")
            self.model(nodes,"paid")
            write_catalog(self.db,uid,"POST","/api/orders",{"product_id":1,"amount_minor":1000})
            order=self.db.execute("SELECT max(id) FROM orders").fetchone()[0]
            for _ in range(2):write_catalog(self.db,uid,"PATCH",f"/api/orders/{order}",{"status":"Завершен"})
            self.model(nodes,"answer")
            payload={"title":"Задание","fields":{"lesson":1,"answer":"Ответ"},"request_id":uuid4().hex}
            for _ in range(2):write_office(self.db,uid,"POST","/api/office/records/answers",payload)
        runs=list(self.db.execute("SELECT source,status FROM process_runs WHERE user_id=? ORDER BY id",(uid,)))
        self.assertEqual([tuple(r) for r in runs],[("registered","done"),("paid","done"),("answer","done")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM crm_tasks WHERE user_id=? AND title='По событию'",(uid,)).fetchone()[0],3)
