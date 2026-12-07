"""Run with python -m unittest discover -s tests from the project directory."""
import json
import tempfile
import unittest
import uuid
from school import write_school
from pathlib import Path

import server
from catalog import RequestError, load_catalog, write_catalog
from office import state, write_office
from office_config import ACTIONS, RECORDS, SETTINGS


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        server.initialize(self.path)
        self.db = server.connect(self.path)
        self.addCleanup(self.db.close)

    def send(self, path, body, method="POST", token=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            return write_office(self.db, 1, method, "/api/office/" + path,
                                dict(body, request_id=token or uuid.uuid4().hex))

    def action(self, key, **values):
        return self.send("actions/"+key, {"fields":values})

    def add(self, section, **fields):
        return self.send("records/"+section, {"title":"Проверка "+section,"fields":fields})["id"]

    def find(self, section):
        return self.db.execute("SELECT id FROM office_records WHERE section=? ORDER BY id LIMIT 1",(section,)).fetchone()[0]

    def test_profile_operations_and_retry(self):
        token = uuid.uuid4().hex
        for _ in range(2):
            self.send("actions/bonus-add",{"fields":{"amount":12.34}},token=token)
        with self.assertRaises(RequestError):
            self.send("actions/bonus-add",{"fields":{"amount":50}},token=token)
        self.action("bonus-subtract",amount=2)
        with self.assertRaises(RequestError):
            self.action("bonus-subtract",amount=100)
        self.assertEqual(server.snapshot(self.db)["bonus_minor"],1034)
        self.action("group-add",group=1)
        self.assertTrue(server.snapshot(self.db)["groups"][0]["member"])
        self.action("group-remove",group=1)
        self.assertFalse(server.snapshot(self.db)["groups"][0]["member"])
        self.action("lesson-grant",lesson=1)
        self.assertTrue(server.snapshot(self.db)["enrolled_courses"])
        self.action("lesson-skip",lesson=1)
        cat=load_catalog(self.db,1)
        lessons=[l for c in cat["courses"] for l in c["lessons"] if l["id"]==1]
        self.assertEqual((lessons[0]["manual"],lessons[0]["skip_stop"]),(1,1))
        self.action("lesson-revoke",lesson=1)
        self.assertFalse(server.snapshot(self.db)["enrolled_courses"])
        self.action("badge-add",record=self.find("badges"))
        self.action("badge-remove",record=self.find("badges"))
        with self.assertRaises(RequestError):
            self.action("badge-remove",record=self.find("badges"))
        self.action("diploma",record=self.find("diplomas"))
        self.action("points",record=self.find("goals"),amount=9)
        self.action("extra",field=1,value="Учебная цель")
        self.action("discount",record=self.find("promos"))
        coupon=state(self.db,1)["options"]["coupons"][0]
        self.action("redeem",coupon=coupon["id"])
        with self.assertRaises(RequestError):
            self.action("redeem",coupon=coupon["id"])
        self.action("order-create",product=1,price=0)
        self.action("duplicate-new",name="Второй профиль")
        duplicate=state(self.db,1)["options"]["duplicates"][0]["id"]
        self.action("merge",duplicate=duplicate)
        self.assertFalse(state(self.db,1)["options"]["duplicates"])
        server.initialize(self.path)
        self.assertEqual(server.snapshot(self.db)["custom_fields"][0]["value"],"Учебная цель")
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_education_communications_and_processes(self):
        self.action("survey",record=self.find("forms"),answer="Ответ ученика")
        self.action("take-test",record=self.find("test-list"),answer="4")
        self.action("process",record=self.find("processes"))
        self.assertTrue(self.db.execute("SELECT 1 FROM crm_tasks WHERE title='Проверить результаты ученика'").fetchone())
        v=self.add("live",when="2027-01-01T10:00")
        with self.assertRaises(RequestError):
            self.action("webinar-join",record=v)
        for k in ("webinar-start","webinar-join","webinar-end"):
            self.action(k,record=v)
        a=self.add("answers",lesson=1,answer="Решение")
        self.action("accept-answer",record=a)
        def passed():
            return next(l["passed"] for c in load_catalog(self.db,1)["courses"] for l in c["lessons"] if l["id"]==1)
        self.assertTrue(passed())
        self.action("return-answer",record=a,comment="Доработка")
        self.assertFalse(passed())
        f=self.add("funnels",stages="Старт\nРезультат")
        self.action("advance",record=f); self.action("advance",record=f)
        with self.assertRaises(RequestError):
            self.action("advance",record=f)
        self.action("chat-invite",record=self.find("chats"))
        self.action("chat-post",record=self.find("chats"),body="Сообщение в чат")
        self.action("mail-create",title="Письмо",channel="Email",body="Текст",category="Общие рассылки")
        with self.assertRaises(RequestError):
            self.action("mail-send",record=self.find("mailing-list"))
        with self.db:
            server.update_profile(self.db,{"subscribe_status":"Все сообщения"})
        self.action("mail-send",record=self.find("mailing-list"))
        for key in ["send-facebook","send-vk","send-whatsapp","send-viber","send-instagram","send-primary"]:
            self.action(key,body="Тестовое сообщение")
        self.action("message",body="Личное сообщение",channel="Telegram")
        self.action("staff-notify",recipient="Менеджер",body="Готово")
        self.action("partner-enroll"); self.action("partner-link",record=self.find("partners"))
        self.action("partner-notify",record=self.find("partners"),body="Уведомление")
        self.action("callback",url="https://example.test/event",method="POST")
        events=state(self.db,1)["events"]
        self.assertEqual(len([e for e in events if e["action"]=="outbox"]),10)
        self.assertEqual(next(e["amount"] for e in events if e["action"]=="take-test"),1)

    def test_module_stop_lesson_review_and_next_lesson(self):
        def catalog(method,path,body):
            with self.db:
                return write_catalog(self.db,1,method,path,body)
        catalog("POST","/api/courses",{"title":"Учебная программа"})
        cid=self.db.execute("SELECT max(id) FROM courses").fetchone()[0]
        base=f"/api/courses/{cid}"
        catalog("POST",base+"/modules",{"title":"Первый раздел"})
        for title,stop in [("Практика",True),("Продолжение",False)]:
            catalog("POST",base+"/lessons",{"title":title,"is_stop":stop,"module_position":0})
        lessons=next(c["lessons"] for c in load_catalog(self.db,1)["courses"] if c["id"]==cid)
        first,second=[l["id"] for l in lessons]
        edit={"title":"Практика","body":"Новый материал","module_position":0,"is_stop":True,"version":1}
        catalog("PATCH",base+f"/lessons/{first}",edit)
        with self.assertRaises(RequestError):
            catalog("PATCH",base+f"/lessons/{first}",edit)
        answer={"answer":"Решение","request_id":uuid.uuid4().hex}
        with self.assertRaises(RequestError):
            catalog("POST",f"/api/lessons/{first}/answer",answer)
        catalog("POST","/api/products",{"title":"Курс","course_id":cid})
        product=self.db.execute("SELECT max(id) FROM products").fetchone()[0]
        catalog("POST","/api/orders",{"product_id":product,"amount_minor":1000})
        order=self.db.execute("SELECT max(id) FROM orders").fetchone()[0]
        catalog("PATCH",f"/api/orders/{order}",{"status":"Завершен"})
        with self.assertRaises(RequestError):
            catalog("POST",f"/api/lessons/{second}/answer",answer)
        for _ in range(2):
            catalog("POST",f"/api/lessons/{first}/answer",answer)
        records=[r for r in state(self.db,1)["records"] if r["section"]=="answers"]
        self.assertEqual(len(records),1)
        self.action("accept-answer",record=records[0]["id"])
        catalog("POST",f"/api/lessons/{second}/answer",dict(answer,request_id=uuid.uuid4().hex))

    def test_registration_receipts_and_separate_students(self):
        self.send("settings/user-settings", {"fields":{"confirmation":"Включено","subject":"Подтвердите адрес"},"version":0}, "PUT")
        self.send("settings/mail-settings", {"fields":{"sender":"Школа теста","reply":"reply@example.test","transport":"Telegram"},"version":0}, "PUT")
        signup = {"name":"Второй ученик","phone":"+70000000000","email":"new@example.test"}
        for _ in range(2):
            with self.db:
                self.assertTrue(write_school(self.db,"POST","/api/school/lesson-signup",signup)["pending_confirmation"])
        self.assertEqual(len(server.snapshot(self.db)["users"]),1)
        message = next(e for e in state(self.db,1)["events"] if e["action"]=="outbox")
        self.assertIn("reply@example.test",message["subject"])
        self.assertEqual(message["detail"],"Подтвердите адрес")
        self.action("confirm-email", confirmation=state(self.db,1)["options"]["confirmations"][0]["id"])
        with self.db:
            result = write_school(self.db,"POST","/api/school/lesson-signup",signup)
        self.assertFalse(result["pending_confirmation"])
        student = next(r["id"] for r in server.snapshot(self.db)["users"] if r["email"]==signup["email"])
        with self.db:
            server.add_note(self.db,{"text":"Только для второго ученика"},student)
            server.update_profile(self.db,{"city":"Казань","group_ids":[1]},student)
        self.assertFalse(any(h["text"]=="Только для второго ученика" for h in server.snapshot(self.db)["history"]))
        self.assertEqual(server.snapshot(self.db,student)["profile"]["city"],"Казань")
        self.assertTrue(server.snapshot(self.db,student)["groups"][0]["member"])
        answer=self.add("answers",lesson=1,answer="Решение первого ученика")
        self.assertFalse(any(r["id"]==answer for r in state(self.db,student)["records"]))
        with self.assertRaises(RequestError):
            with self.db:
                write_office(self.db,student,"POST","/api/office/actions/accept-answer",
                            {"fields":{"record":answer},"request_id":uuid.uuid4().hex})
        self.action("send-primary",body="Сообщение")
        self.assertIn("Telegram",next(e for e in state(self.db,1)["events"] if e["action"]=="outbox")["subject"])
        partner = self.find("partners")
        self.action("partner-credit",record=partner,amount=10)
        with self.assertRaises(RequestError):
            self.action("partner-payout",record=partner,amount=11)
        self.action("partner-payout",record=partner,amount=4)
        self.assertEqual(state(self.db,student)["totals"][partner]["partner-payout"]["sum"],-400)

    def test_catalogs_settings_and_widget_restore(self):
        ref_data={"courses":1,"lessons":1,"products":1,"groups":1}
        for key,cfg in RECORDS.items():
            body={}
            for f in cfg["fields"]:
                if not f["required"]:
                    continue
                kind=f["kind"]
                if kind=="ref": value=ref_data[f["source"]]
                elif kind=="select": value=f["options"][0]
                elif kind in ("positive","percent","money"): value=5
                elif kind=="date": value="2027-01-04"
                elif kind=="datetime-local": value="2027-01-04T12:00"
                elif kind=="email": value="demo@example.test"
                else: value="Тест"
                body[f["key"]]=value
            if key=="mailing-list": body["body"]="Текст письма"
            number=self.add(key,**body)
            self.send(f"records/{key}/{number}",{"title":"Правка","fields":body,"version":1},"PATCH")
            with self.assertRaises(RequestError):
                self.send(f"records/{key}/{number}",{"title":"Старая версия","fields":body,"version":1},"PATCH")
        for key in SETTINGS:
            self.send("settings/"+key,{"fields":{},"version":0},"PUT")
            with self.assertRaises(RequestError):
                self.send("settings/"+key,{"fields":{},"version":0},"PUT")
        wid=self.find("widgets")
        self.action("block-add",record=wid,body="Текст блока")
        block=state(self.db,1)["options"]["blocks"][0]["id"]
        for key in ("block-hide","block-restore"):
            self.action(key,record=wid,block=block)
        self.action("widget-copy",record=wid)
        self.assertEqual(len(state(self.db,1)["options"]["blocks"]),2)
        views=json.loads((server.WEB/"views.json").read_text(encoding="utf-8"))
        self.assertTrue(all(p["coverage"] in {"local","local-simulation"} for p in views["pages"].values()))
        self.assertTrue(all("field" in entry or entry["operation"] in ACTIONS for entry in views["actions"]))
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
