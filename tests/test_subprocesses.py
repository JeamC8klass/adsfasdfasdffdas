import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import processes
import role_api
import server
from catalog import RequestError, write_catalog
from office import set_group_membership


def end(name, outcome="neutral"):
    return {"id":name, "type":"end", "outcome":outcome}


def call(pid, **exits):
    return {"id":"call", "type":"subprocess", "value":pid, "exits":exits}


class SubprocessTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "nested.db"
        server.initialize(self.path)
        self.db = server.connect(self.path)
        self.addCleanup(self.db.close)
        self.root, self.middle, self.leaf = [self.db.execute(
            "INSERT INTO office_records(section,title,fields) VALUES('processes',?,'{}')", (title,)).lastrowid
            for title in ("Основной", "Вложенный", "Проверка группы")]

    def save(self, pid, nodes, obj="user", published=False, trigger="manual"):
        return processes.save_design(self.db, pid, {"graph":{"nodes":nodes, "start":nodes[0]["id"], "object":obj},
            "version":processes.design(self.db,pid)["version"], "published":published, "trigger":trigger})

    def tree(self, delay=False):
        branch = {"id":"check", "type":"condition", "field":"group", "value":1, "yes":"yes", "no":"no"}
        leaf = [branch, end("yes","positive"), end("no","negative")]
        if delay:
            leaf.insert(0, {"id":"later","type":"delay","value":2,"next":"check"})
        self.save(self.leaf, leaf)
        self.save(self.middle,[call(self.leaf, yes="yes", no="no"),end("yes"),end("no")])
        self.save(self.root,[call(self.middle, yes="success", no="reject"),
            {"id":"success","type":"task","value":"В группе","next":"finish"},
            {"id":"reject","type":"task","value":"Вне группы","next":"finish"},end("finish")],obj="order",published=True)
        write_catalog(self.db,1,"POST","/api/orders",{"product_id":1,"amount_minor":1000})
        return self.db.execute("SELECT max(id) FROM orders WHERE user_id=1").fetchone()[0]

    def test_outlets_user_projection_preview_and_idempotence(self):
        with self.db:
            order = self.tree()
            for member, exit_id, title in [(True,"yes","В группе"),(False,"no","Вне группы")]:
                set_group_membership(self.db,1,1,member)
                before = self.db.execute("SELECT count(*) FROM process_runs").fetchone()[0]
                dry = role_api.write(self.db,{"role":"admin"},"POST",f"/api/processes/{self.root}/preview",
                                     {"request_id":"preview-test", "user_id":1,"object_id":order})
                self.assertEqual(dry["children"][0]["children"][0]["finish_node"],exit_id)
                self.assertEqual(self.db.execute("SELECT count(*) FROM process_runs").fetchone()[0],before)
                rid = processes.launch(self.db,self.root,1,exit_id,object_id=order)
                self.assertEqual(processes.launch(self.db,self.root,1,exit_id,object_id=order),rid)
                result = processes.run_detail(self.db,rid)
                child = result["children"][0]
                self.assertEqual((result["status"],result["object_id"],child["object_type"],child["object_id"]),("done",order,"user",1))
                self.assertEqual((child["finish_node"], child["children"][0]["finish_node"]), (exit_id,exit_id))
                self.assertEqual(self.db.execute("SELECT count(*) FROM crm_tasks WHERE title=?", (title,)).fetchone()[0],1)

    def test_resume_frozen_tree_after_restart_and_cancel(self):
        with self.db:
            order = self.tree(delay=True)
            rid = processes.launch(self.db,self.root,1,object_id=order)
            second = processes.launch(self.db,self.root,1,object_id=order)
            cancelled = processes.cancel(self.db,self.root,second)
            self.assertEqual(cancelled["children"][0]["children"][0]["status"],"cancelled")
            self.assertEqual(cancelled["children"][0]["status"],"cancelled")
            # Replace the template without changing its public outlets, while its old version waits.
            self.save(self.leaf,[{"id":"c","type":"condition","field":"group","value":2,"yes":"no","no":"yes"},
                                 end("yes"),end("no")])
        with closing(server.connect(self.path)) as db, patch("processes.time.time",return_value=time.time()+30):
            for _ in range(6):
                processes.tick(db)
            result=processes.run_detail(db,rid)
            leaf=result["children"][0]["children"][0]
            self.assertEqual(result["status"],"done")
            self.assertEqual(leaf["version"],1)
            self.assertEqual(leaf["steps"][0]["node"],"later")
            self.assertEqual(db.execute("SELECT count(*) FROM process_runs WHERE root_run_id=?", (rid,)).fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM crm_tasks WHERE title IN ('В группе','Вне группы')").fetchone()[0],1)

    def test_root_freezes_unstarted_template_and_child_failure_wakes_parent(self):
        order = self.tree(delay=True)
        graph = processes.design(self.db,self.root)["graph"]
        self.save(self.root,[{"id":"pause","type":"delay","value":2,"next":"call"},*graph["nodes"]],
                  obj="order",published=True)
        early = time.time()
        with self.db:
            rid = processes.launch(self.db,self.root,1,object_id=order)
            self.assertEqual(processes.run_detail(self.db,rid)["children"],[])
            # A fresh launch will see v2, but the waiting root already captured v1.
            self.save(self.leaf,[{"id":"c","type":"condition","field":"group","value":2,"yes":"no","no":"yes"},
                                 end("yes"),end("no")])
        with patch("processes.time.time",return_value=early+5):
            processes.tick(self.db)
            grandchild = processes.run_detail(self.db,rid)["children"][0]["children"][0]
            self.assertEqual((grandchild["status"],grandchild["version"]),("waiting",1))
            with self.db:
                processes.cancel(self.db,self.leaf,grandchild["id"])
            processes.tick(self.db)
            processes.tick(self.db)
            result=processes.run_detail(self.db,rid)
            self.assertEqual(result["status"],"failed")
            self.assertEqual(result["children"][0]["status"],"failed")
            self.assertIn("Остановлен",result["error"])

    def test_reject_incompatible_shared_templates_and_cycles(self):
        self.tree()
        with self.assertRaises(RequestError):
            self.save(self.leaf,[call(self.middle,yes="yes",no="no"),end("yes"),end("no")])
        for kwargs in ({"obj":"purchase"},{"published":True},{"trigger":"registered"}):
            with self.assertRaises(RequestError):
                self.save(self.leaf,[{"id":"c","type":"condition","field":"group","value":1,"yes":"yes","no":"no"},
                                    end("yes"),end("no")],**kwargs)
        with self.assertRaises(RequestError):
            self.save(self.leaf,[end("removed")])
        with self.assertRaises(RequestError):
            self.save(self.root,[call(self.root, finish="finish"),end("finish")])
        with self.assertRaises(RequestError):
            processes.launch(self.db,self.middle,1)
        self.assertEqual(processes.design(self.db,self.leaf)["version"],1)
