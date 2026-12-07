"""Individual permissions for the employee workspace."""
import json

from catalog import RequestError, check_fields

PERMISSIONS = {
    "users.view": "Просматривать список учеников",
    "users.card": "Видеть контактные данные в карточке ученика",
    "users.groups": "Управлять группами учеников",
    "tasks.view": "Видеть задачи и их исполнение",
    "tasks.edit": "Менять статус задач",
    "processes.run": "Запускать включённые процессы",
    "processes.history": "Смотреть историю запусков",
    "processes.stop": "Останавливать ожидающие процессы",
    "processes.design": "Редактировать, тестировать и включать схемы",
}
DEFAULT = ("tasks.view", "tasks.edit", "processes.run")
REQUIRES = {"users.card": "users.view", "users.groups": "users.view",
            "tasks.edit": "tasks.view", "processes.stop": "processes.history"}


def permissions(stored):
    return list(DEFAULT) if stored is None else json.loads(stored)


def allowed(account, name):
    return account["role"] == "admin" or (
        account["role"] == "manager" and name in account["permissions"])


def require(account, *names):
    if not any(allowed(account, name) for name in names):
        raise RequestError(403, "Недостаточно прав для этого действия.")


def accounts(db):
    result = []
    for row in db.execute("SELECT id,login,role,user_id,permissions,permissions_version FROM local_accounts ORDER BY id"):
        item = dict(row)
        item["permissions"] = permissions(row["permissions"]) if row["role"] == "manager" else []
        result.append(item)
    return {"accounts": result, "permissions": PERMISSIONS, "requires": REQUIRES}


def update(db, account_id, body):
    check_fields(body, {"permissions", "version"})
    row = db.execute("SELECT role,permissions_version FROM local_accounts WHERE id=?", (account_id,)).fetchone()
    if not row or row["role"] != "manager":
        raise RequestError(422, "Выберите учётную запись сотрудника.")
    values = body["permissions"]
    if not isinstance(values, list) or not all(isinstance(v, str) and v in PERMISSIONS for v in values):
        raise RequestError(422, "Выберите права из списка.")
    for name, dependency in REQUIRES.items():
        if name in values and dependency not in values:
            raise RequestError(422, "Требуется право «" + PERMISSIONS[dependency] + "».")
    if type(body["version"]) is not int or body["version"] != row["permissions_version"]:
        raise RequestError(409, "Права уже изменили. Обновите страницу.")
    db.execute("UPDATE local_accounts SET permissions=?,permissions_version=permissions_version+1 WHERE id=?",
               (json.dumps(sorted(set(values))), account_id))
    return {"saved": True, "version": body["version"] + 1}
