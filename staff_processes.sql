BEGIN IMMEDIATE;
ALTER TABLE local_accounts ADD COLUMN permissions TEXT;
ALTER TABLE local_accounts ADD COLUMN permissions_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE process_runs ADD COLUMN parent_run_id INTEGER REFERENCES process_runs(id);
ALTER TABLE process_runs ADD COLUMN parent_node TEXT;
ALTER TABLE process_runs ADD COLUMN root_run_id INTEGER REFERENCES process_runs(id);
ALTER TABLE process_runs ADD COLUMN subplans TEXT NOT NULL DEFAULT '{}';
ALTER TABLE process_runs ADD COLUMN finish_node TEXT;
CREATE UNIQUE INDEX process_child ON process_runs(parent_run_id,parent_node) WHERE parent_run_id IS NOT NULL;
CREATE INDEX process_step_run ON process_steps(run_id,id);
-- Two disabled local examples, with no automatic events or external dependencies.
CREATE TEMP TABLE example_process (template_id INTEGER);
INSERT INTO office_records(section,title,fields) VALUES
    ('processes','Шаблон · Проверка статуса заказа','{"step":"Создать задачу","body":"Проверка статуса заказа"}');
INSERT INTO example_process VALUES(last_insert_rowid());
INSERT INTO process_designs(process_id,version,trigger,published,graph)
    SELECT template_id,1,'manual',0,'{"object":"order","start":"check","nodes":[
        {"id":"check","type":"condition","field":"order-status","value":"Завершен","yes":"paid","no":"open"},
        {"id":"paid","type":"end","title":"Заказ завершён","outcome":"positive"},
        {"id":"open","type":"end","title":"Заказ требует проверки","outcome":"neutral"}]}' FROM example_process;
INSERT INTO office_records(section,title,fields) VALUES
    ('processes','Пример · Разбор заказа','{"step":"Создать задачу","body":"Проверить заказ"}');
INSERT INTO process_designs(process_id,version,trigger,published,graph)
    SELECT last_insert_rowid(),1,'manual',0,json_set('{"object":"order","start":"inspect","nodes":[
        {"id":"inspect","type":"subprocess","exits":{"paid":"done","open":"task"}},
        {"id":"task","type":"task","value":"Проверить заказ ученика","next":"done"},
        {"id":"done","type":"end","title":"Разбор завершён"}]}','$.nodes[0].value',template_id) FROM example_process;
DROP TABLE example_process;
PRAGMA user_version=10;
COMMIT;
