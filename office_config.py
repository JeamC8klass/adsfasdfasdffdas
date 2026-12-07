"""Fields shared by the local GetCourse forms and their request validators."""


def field(key, label, kind="text", *, required=False, options=(), source="", default=None):
    value = {"key": key, "label": label, "kind": kind, "required": required}
    if options:
        value["options"] = list(options)
    if source:
        value["source"] = source
    if default is not None:
        value["default"] = default
    return value


def choice(key, label, *values):
    return field(key, label, "select", options=values, required=True, default=values[0])


def ref(key, label, source, required=True):
    return field(key, label, "ref", source=source, required=required)


def module(button, *fields):
    return {"button": button, "fields": list(fields)}


def action(title, *fields):
    return {"title": title, "fields": list(fields)}


BODY = field("body", "Текст", "textarea", required=True)
DESC = field("description", "Описание", "textarea")
TAGS = field("tags", "Теги")
WHEN = field("when", "Дата и время", "datetime-local", required=True)
TITLE = field("title", "Название", required=True)
QUESTION = field("question", "Вопрос", "textarea", required=True)
ANSWER = field("answer", "Ответ", "textarea", required=True)
COURSE = ref("course", "Тренинг", "courses")
LESSON = ref("lesson", "Урок", "lessons")
CHANNELS = ("Email", "Telegram", "VK", "WhatsApp", "Viber", "Max", "Instagram", "Facebook")
CHANNEL = choice("channel", "Транспорт", *CHANNELS)
STEPS = ("Создать задачу", "Добавить в группу", "Отправить сообщение")
RECORDS = {
    "widgets": module("Создать виджет", choice("type", "Тип", "Текст", "Форма"), BODY, TAGS),
    "live": module("Создать вебинар", WHEN, DESC),
    "schedule": module("Добавить событие", LESSON, WHEN, field("teacher", "Учитель")),
    "answers": module("Добавить ответ", LESSON, ANSWER),
    "test-list": module("Создать тестирование", QUESTION, field("correct", "Правильный ответ", required=True), TAGS),
    "diplomas": module("Создать диплом", DESC),
    "goals": module("Создать цель", field("target", "Целевое количество баллов", "positive", required=True)),
    "quality-all": module("Добавить отзыв", COURSE, choice("rating", "Оценка", "5", "4", "3", "2", "1"), BODY),
    "forms": module("Создать анкету", QUESTION, choice("status", "Статус", "Активна", "Черновик", "Закрыта")),
    "dashboards": module("Создать дашборд", choice("metric", "Показатель", "Заказы", "Покупки", "Задачи", "Посещения"), TAGS),
    "funnels": module("Создать воронку", field("stages", "Этапы, по одному в строке", "lines", required=True)),
    "processes": module("Создать процесс", choice("step", "Операция", *STEPS), field("body", "Текст задачи или сообщения", "textarea"), ref("group", "Группа", "groups", False)),
    "crm-training": module("Добавить материал", BODY),
    "helpdesk": module("Создать обращение", BODY, choice("status", "Статус", "Новое", "В работе", "Закрыто")),
    "mailing-list": module("Создать рассылку", CHANNEL, field("category", "Категория", required=True, default="Общие рассылки"), ref("template", "Шаблон", "templates", False), field("body", "Текст сообщения", "textarea")),
    "templates": module("Создать шаблон", BODY, CHANNEL),
    "partners": module("Добавить партнёра", field("email", "Email", "email", required=True)),
    "promos": module("Создать промоакцию", field("percent", "Скидка, %", "percent", required=True), field("limit", "Количество кодов", "positive", required=True), field("start", "Дата начала", "date"), field("end", "Дата завершения", "date")),
    "streams": module("Создать поток", ref("product", "Продукт", "products"), field("start", "Начало", "date", required=True), field("end", "Завершение", "date", required=True), field("capacity", "Мест", "positive", required=True)),
    "chats": module("Создать чат", DESC),
    "ads": module("Создать кампанию", field("source", "Источник", required=True), field("budget", "Тестовый бюджет, ₽", "money", required=True), DESC),
    "badges": module("Создать бейджик", DESC),
    "blog": module("Создать запись", BODY, choice("status", "Статус", "Черновик", "Опубликована")),
}
MESSENGERS = {"vk": "VK", "telegram": "Telegram", "whatsapp": "WhatsApp", "max": "Max", "viber": "Viber", "instagram": "Instagram"}
for key, label in MESSENGERS.items():
    RECORDS[key] = module("Добавить подключение", field("address", "Название канала", required=True), choice("enabled", "Состояние", "Включено", "Отключено"))

SETTINGS = {
    "showcase": [field("title", "Название витрины", default="Витрина курсов"), ref("product", "Продукт на витрине", "products", False), choice("published", "Витрина", "Скрыта", "Опубликована")],
    "user-settings": [choice("confirmation", "Подтверждение Double-Opt-In", "Выключено", "Включено"), field("subject", "Тема письма", default="Подтверждение email"), field("body", "Текст письма", "textarea")],
    "mail-settings": [field("sender", "Имя отправителя", default="Учебная школа"), field("reply", "Обратный адрес", "email", default="school@example.test"), choice("transport", "Транспорт по умолчанию", *CHANNELS)],
    "app-school": [field("title", "Название школы", default="Учебная школа"), DESC, choice("catalog", "Каталог тренингов", "Показывать", "Скрыть")],
    "public-settings": [choice("country", "Показывать страну и город", "Да", "Нет"), choice("registered", "Показывать дату регистрации", "Да", "Нет")],
    "site-settings": [field("title", "Название сайта", default="Учебная школа"), DESC],
    "appearance": [field("title", "Название аккаунта", default="anofedorenko")],
    "site-menu": [field("title", "Название пункта меню", default="Тренинги"), choice("target", "Раздел", "Тренинги", "Витрина курсов", "Чаты")],
    "checkout": [field("text", "Текст страницы оплаты", "textarea", default="Оплата учебного заказа")],
}
READ_ONLY = {"traffic", "user-stat", "merge-users", "inbox", "billing", "notifications"}
NOTE = field("comment", "Комментарий", "textarea")
BADGE = ref("record", "Бейджик", "badges")
PARTNER = ref("record", "Партнёр", "partners")
AMOUNT = field("amount", "Сумма, ₽", "money", required=True)
MAIL = [TITLE, CHANNEL, field("category", "Категория", required=True, default="Общие рассылки"), BODY]
ACTIONS = {
    "survey": action("Добавить запись анкеты", ref("record", "Анкета", "forms"), ANSWER),
    "lesson-grant": action("Выдать доступ к уроку", LESSON),
    "lesson-skip": action("Пропустить стоп-урок", LESSON),
    "lesson-revoke": action("Забрать ранее выданный доступ к уроку", LESSON),
    "partner-notify": action("Уведомить партнера", PARTNER, BODY),
    "partner-enroll": action("Сделать партнером"),
    "partner-link": action("Закрепить за партнером", PARTNER),
    "mail-create": action("Создать рассылку", *MAIL),
    "mail-send": action("Отправить письмо по рассылке", ref("record", "Рассылка", "mailing-list")),
    "staff-notify": action("Уведомить сотрудника", field("recipient", "Сотрудник", required=True, default="Тестовый администратор"), BODY),
    "message": action("Отправить сообщение", CHANNEL, BODY),
    "discount": action("Выдать пользователю скидку", ref("record", "Промоакция", "promos")),
    "diploma": action("Выдать пользователю диплом", ref("record", "Диплом", "diplomas")),
    "process": action("Запустить процесс", ref("record", "Процесс", "processes"), ref("order","Заказ","orders",False), ref("purchase","Покупка","purchases",False)),
    "bonus-add": action("Начислить бонусные рубли", AMOUNT, NOTE),
    "bonus-subtract": action("Списать бонусные рубли", AMOUNT, NOTE),
    "points": action("Добавить баллы по шкале", ref("record", "Шкала", "goals"), field("amount", "Баллы", "positive", required=True)),
    "redeem": action("Погасить промокод", ref("coupon", "Промокод", "coupons")),
    "badge-add": action("Выдать бейджик", BADGE),
    "badge-remove": action("Забрать бейджик", BADGE),
    "chat-invite": action("Пригласить в чат", ref("record", "Чат", "chats")),
    "extra": action("Изменить значение доп. поля", ref("field", "Поле", "custom"), field("value", "Значение", "textarea")),
    "callback": action("Вызвать url", field("url", "URL", "url", required=True), choice("method", "Метод", "GET", "POST")),
}
for key, channel, title in [
    ("facebook", "Facebook", "Отправить facebook сообщение"), ("vk", "VK", "Отправить сообщение в vk"),
    ("whatsapp", "WhatsApp", "Отправить сообщение в WhatsApp"), ("viber", "Viber", "Отправить сообщение в Viber"),
    ("instagram", "Instagram", "Отправить сообщение в Instagram*"), ("primary", "", "Отправить сообщение в основной мессенджер"),
]:
    ACTIONS["send-" + key] = dict(action(title, BODY), channel=channel)

ROW_ACTIONS = {
    "live": ["webinar-start", "webinar-join", "webinar-end"], "schedule": ["event-done"],
    "answers": ["accept-answer", "return-answer"], "test-list": ["take-test"], "diplomas": ["diploma"],
    "goals": ["points"], "forms": ["survey"], "funnels": ["advance"], "processes": ["process"],
    "crm-training": ["study"], "helpdesk": ["reply"], "mailing-list": ["mail-send"],
    "promos": ["discount"], "streams": ["enroll"], "chats": ["chat-invite", "chat-post"],
    "ads": ["ad-visit"], "partners": ["partner-link"], "badges": ["badge-add", "badge-remove"],
}
for key, title, source, extra in [
    ("webinar-start", "Начать вебинар", "live", []), ("webinar-join", "Войти в комнату", "live", []),
    ("webinar-end", "Завершить вебинар", "live", []), ("event-done", "Отметить проведение", "schedule", []),
    ("accept-answer", "Принять ответ", "answers", [NOTE]), ("return-answer", "Вернуть на доработку", "answers", [NOTE]),
    ("take-test", "Пройти тестирование", "test-list", [ANSWER]), ("advance", "Перейти на следующий этап", "funnels", []),
    ("study", "Отметить изученным", "crm-training", []), ("reply", "Ответить", "helpdesk", [BODY]),
    ("enroll", "Записаться в поток", "streams", []), ("chat-post", "Написать в чат", "chats", [BODY]),
    ("ad-visit", "Тестовый переход", "ads", []),
]:
    ACTIONS[key] = action(title, ref("record", "Запись", source), *extra)
RECORDS["promos"]["fields"].append(field("priority", "Приоритет", "positive", default=1))
RECORDS["streams"]["fields"].append(field("place", "Место проведения"))
for section in ("processes", "mailing-list"):
    RECORDS[section]["fields"].append(TAGS)
ACTIONS["inbox-new"] = action("Создать входящее сообщение", BODY)
ACTIONS["confirm-email"] = action("Подтвердить учебный адрес", ref("confirmation", "Адрес", "confirmations"))
ACTIONS["student-create"] = action("Добавить пользователя", field("name", "Имя", required=True),
                                    field("email", "Email", "email", required=True), field("phone", "Телефон"))
ACTIONS["partner-credit"] = action("Начислить вознаграждение", PARTNER, AMOUNT, NOTE)
ACTIONS["partner-payout"] = action("Зарегистрировать тестовую выплату", PARTNER, AMOUNT, NOTE)
ROW_ACTIONS["partners"] += ["partner-credit", "partner-payout"]
ACTIONS["like"] = action("Нравится")
ACTIONS["duplicate-new"] = action("Добавить тестовый дубль", field("name", "Отображаемое имя", required=True))
ACTIONS["merge"] = action("Объединить с карточкой", ref("duplicate", "Дубликат", "duplicates"))
ACTIONS["visit"] = action("Тестовое посещение", field("source", "Источник", required=True))
ACTIONS["bill"] = action("Оплатить тестовый период", choice("months", "Период", "1", "3", "12"))
ACTIONS["order-create"] = action("Создать заказ", ref("product","Продукт","products"),
                                 field("price","Стоимость, ₽","price",required=True))
ACTIONS["group-add"] = action("Добавить в группу", ref("group","Группа","groups"))
ACTIONS["group-remove"] = action("Удалить из группы", ref("group","Группа","groups"))
ACTIONS["widget-copy"] = action("Копировать", ref("record","Виджет","widgets"))
ACTIONS["widget-hide"] = action("Удалить или восстановить виджет", ref("record","Виджет","widgets"))
for k, caption in (("block-add","Добавить блок"),("block-hide","Удалить блок"),("block-restore","Восстановить блок")):
    parameter = BODY if k=="block-add" else ref("block","Блок","blocks")
    ACTIONS[k] = action(caption, ref("record","Виджет","widgets"), parameter)
ROW_ACTIONS["widgets"] = ["block-add","block-hide","block-restore","widget-copy","widget-hide"]
for key, label in MESSENGERS.items():
    op = "channel-" + key
    ACTIONS[op] = dict(action("Тестовое сообщение", ref("record","Канал",key), BODY), channel=label)
    ROW_ACTIONS[key] = [op]
