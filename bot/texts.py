"""Every text the bot shows lives here, so it can be changed without touching the code.

Rules for editing:
- Texts are HTML (Telegram parse_mode=HTML). <b>bold</b>, <i>italic</i>, <code>code</code> work.
  If you need a literal <, > or & write &lt; &gt; &amp;.
- Words in {curly_braces} are filled in by the bot (dates, links, numbers). Keep them as they are.
- Screens marked "client text" are the owner's wording, word for word. Change them only when she asks.
"""

# --- Bot profile (what people see before pressing Start) -------------------------------------
# Set by the bot on start (python -m bot.profile_setup does it by hand). Limits: name 64,
# description 512, short description 120 characters.

BOT_NAME = "Booty Mamy"
BOT_DESCRIPTION = (
    "Привет! 🫶 Это бот фитнес школы Booty Mamy.\n"
    "\n"
    "20 мини-комплексов по 10 минут на ягодицы, пресс и осанку — для мам, у которых мало времени, "
    "но много желания вернуть себе сильное тело.\n"
    "\n"
    "Здесь можно:\n"
    "✔️ купить курс и сразу попасть в закрытый канал с видео\n"
    "✔️ посмотреть, сколько дней доступа осталось\n"
    "✔️ пригласить подругу со скидкой −10%\n"
    "\n"
    "Жми кнопку внизу — и начнём 🥳"
)
BOT_SHORT_DESCRIPTION = "Фитнес школа Booty Mamy 🫶 20 мини-комплексов по 10 минут для мам: ягодицы, пресс, осанка"

# --- Main menu (reply keyboard under the input field) ---------------------------------------

BTN_BUY = "Купить курс"
BTN_PROFILE = "Мой профиль"
BTN_INFO = "Информация"
MENU_PLACEHOLDER = "Выбери пункт меню"

# --- /start: client text ---------------------------------------------------------------------

WELCOME = (
    "👋 Добро пожаловать в фитнес школу Booty Mamy \n"
    "\n"
    "Здесь ты найдёшь 20 онлайн мини-комплексов упражнений, которые помогут укрепить мышцы живота и ягодиц, "
    "улучшить осанку, развить мобильность и сделать тело сильнее и функциональнее\n"
    "\n"
    "Всего 10 минут в день, чтобы уделить внимание своему телу, сформировать полезную привычку "
    "и постепенно двигаться к желаемому результату\n"
    "\n"
    "Тренируйся дома или в зале в удобное для тебя время\n"
    "\n"
    "🫂Поддержка: @{support}\n"
    "🖼️Инстаграм: @{instagram}"
)

# --- "Купить курс": client text ----------------------------------------------------------------

BUY_COURSE = (
    "Твой курс: \n"
    "✔️20 мини-комплексов \n"
    "✔️Короткие тренировки по 10 минут\n"
    "✔️Работа над мышцами живота и ягодицами\n"
    "✔️Улучшение осанки\n"
    "✔️Доступ к видео в закрытом Telegram-канале\n"
    "Доступ к курсу:\n"
    "✔️30 дней с момента покупки\n"
    "✔️Автоматическая выдача доступа в закрытый Telegram-канал после успешной оплаты\n"
    "➕7 дней бесплатно в подарок!\n"
    "\n"
    "Итого 37 дней доступа к тренировкам\n"
    "Инвентарь для курса:\n"
    "✔️Гиря 4-6 кг\n"
    "✔️Коврик для тренировок\n"
    "✔️Роллер\n"
    "✔️Фитнес-резинки\n"
    "✔️Пилатес-мяч\n"
    "💵 {price}"
)

# --- "Купить курс" for someone who has paid before: renewal 550 Kc / 30 days (owner's answers p.5-6) ---

RENEW_COURSE = (
    "<b>Продление доступа к курсу Booty Mamy</b> 🫶\n"
    "\n"
    "✔️{days} доступа к тренировкам\n"
    "✔️Все 20 мини-комплексов в закрытом Telegram-канале\n"
    "✔️Если доступ ещё активен — дни добавятся к текущей дате окончания, ничего не сгорит\n"
    "\n"
    "💵 {price}"
)
BTN_GO_TO_PAYMENT = "Перейти к оплате"
BTN_BACK = "Вернуться"

# How a price is written. The owner confirmed "Kč" with the hacek (answers 30.11, p.12)
PRICE_CZK = "{amount} Kč"
PRICE_STARS = "{amount} ⭐"

# --- Already active, buying again extends ------------------------------------------------------

ALREADY_ACTIVE = (
    "Твой доступ к курсу активен до <b>{end}</b>.\n"
    "\n"
    "Продление — {days} за {price}. Доступ продлится до <b>{new_end}</b>: "
    "дни добавятся к текущей дате окончания, ничего не сгорит."
)
BTN_EXTEND = "Продлить"

# --- Checkout ---------------------------------------------------------------------------------

INVOICE_TITLE = "Курс Booty Mamy"
INVOICE_DESCRIPTION = "{days} доступа к тренировкам в закрытом Telegram-канале"
INVOICE_DESCRIPTION_DISCOUNT = "{days} доступа к тренировкам в закрытом Telegram-канале. Скидка {percent}% по приглашению подруги"
INVOICE_LABEL = "Доступ на {days}"

STRIPE_CHECKOUT = (
    "Оплата картой — <b>{price}</b> за {days} доступа\n"
    "\n"
    "Нажми кнопку ниже: откроется защищённая страница оплаты. "
    "Доступ придёт сюда автоматически, как только платёж подтвердится."
)
STRIPE_CHECKOUT_DISCOUNT = (
    "Оплата картой — <b>{price}</b> вместо {old_price}, скидка {percent}% по приглашению подруги 🎁\n"
    "\n"
    "Нажми кнопку ниже: откроется защищённая страница оплаты. "
    "Доступ придёт сюда автоматически, как только платёж подтвердится."
)
BTN_PAY_LINK = "Оплатить {price}"
STRIPE_PRODUCT_NAME = "Курс Booty Mamy — {days} доступа"

# PAYMENT_PROVIDER=test only: a fake payment for the test stand, no money moves
TEST_CHECKOUT = (
    "🧪 Тестовый режим: деньги не списываются\n"
    "\n"
    "Сумма заказа — <b>{price}</b>{discount}, доступ на {days}.\n"
    "Нажми кнопку ниже — бот проведёт заказ так же, как настоящую оплату, и сразу откроет доступ."
)
TEST_CHECKOUT_DISCOUNT = " вместо {old_price}, скидка {percent}% по приглашению подруги 🎁"
BTN_TEST_PAY = "💳 Оплатить (тест)"

PAYMENT_WAITING = (
    "Ждём подтверждения оплаты от платёжной системы — обычно это меньше минуты. "
    "Как только оно придёт, бот сразу пришлёт доступ."
)
PAYMENT_FAILED = (
    "Оплата не прошла, деньги не списаны.\n"
    "\n"
    "Можно попробовать ещё раз. Если не получается — напиши в поддержку @{support}."
)
BTN_RETRY_PAYMENT = "Повторить оплату"
PAYMENT_START_ERROR = (
    "Не получилось открыть оплату. Попробуй ещё раз через минуту — "
    "если не выйдет, напиши в поддержку @{support}."
)
PRECHECKOUT_STALE = "Этот счёт уже недействителен. Нажми «Купить курс», чтобы получить новый — звёзды не списаны."

# --- Successful payment: client text ------------------------------------------------------------

PAYMENT_SUCCESS = (
    "🥳Доступ к курсу Booty Mamy успешно оформлен\n"
    "Период: {period}\n"
    "Дата окончания: {end}\n"
    "Ты получаешь доступ к курсу в закрытом Telegram-канале\n"
    "🫰🏻Нажми на кнопку ниже, чтобы перейти в канал с тренировками"
)
BTN_GO_TO_CHANNEL = "Перейти в телеграм-канал"

# --- Profile: client text with emoji, a text message with buttons (owner's answers p.9, variant a) ---

PROFILE_ACTIVE = (
    "👤 <b>Твой профиль Booty Mamy</b>\n"
    "\n"
    "<b>Информация о курсе</b>\n"
    "📅 Дата начала: {start}\n"
    "🏁 Дата окончания: {end}\n"
    "✅ Статус доступа: Активен\n"
    "⏳ До окончания доступа осталось: {days_left}\n"
    "🏋️‍♀️ Твой курс: 20 мини-комплексов"
)
PROFILE_INACTIVE = (
    "👤 <b>Твой профиль Booty Mamy</b>\n"
    "\n"
    "⛔️ Статус: Не активен"
)
# Added under PROFILE_INACTIVE when there was access before (TZ p.11)
PROFILE_ENDED_LINE = "\n🏁 Доступ закончился: {end}"
BTN_TRAININGS = "Перейти к тренировкам"
BTN_INVITE = "Пригласить друга −10%"
BTN_SUPPORT = "Поддержка"
BTN_RENEW = "Продлить доступ"

# --- Information ------------------------------------------------------------------------------
# Owner's answers p.13: course description with checkmarks, refund rules, link to the privacy policy.
# Refunds (p.3): none, except technical problems, those go through support.

INFO = (
    "<b>О курсе Booty Mamy</b>\n"
    "✔️20 мини-комплексов по 10 минут\n"
    "✔️Мышцы живота и ягодиц, осанка и мобильность\n"
    "✔️Видео в закрытом Telegram-канале — тренируйся дома или в зале в удобное время\n"
    "\n"
    "<b>Доступ</b>\n"
    "✔️{days} с момента оплаты: 30 дней + 7 в подарок\n"
    "✔️Вход в канал открывается автоматически после оплаты и закрывается, когда срок заканчивается\n"
    "✔️Продление — {renewal_days} за {renewal_price}, дни добавляются к текущей дате окончания\n"
    "\n"
    "<b>Возврат</b>\n"
    "Возврат оплаты не предусмотрен. Если возникла техническая проблема с оплатой или доступом — "
    "напиши в поддержку @{support}, решим.\n"
    "\n"
    "🫂Поддержка: @{support}\n"
    "🖼️Инстаграм: @{instagram}"
)
BTN_PRIVACY = "Политика обработки данных"

# --- Referral -------------------------------------------------------------------------------------

REFERRAL = (
    "<b>Пригласи подругу — ей скидка {percent}%, тебе +{bonus_days}</b>\n"
    "\n"
    "Подруга, которая придёт по твоей ссылке, получит скидку {percent}% на первую покупку курса. "
    "Когда она оплатит, мы добавим тебе {bonus_days} доступа.\n"
    "\n"
    "Твоя ссылка:\n"
    "<code>{link}</code>\n"
    "\n"
    "Готовый текст для подруги — нажми «Отправить подруге» или скопируй:\n"
    "<i>{share_text}</i> {link}"
)
REFERRAL_SHARE_TEXT = (
    "Я тренируюсь в фитнес школе Booty Mamy — 10 минут в день на живот, ягодицы и осанку. "
    "По моей ссылке скидка {percent}% на курс:"
)
BTN_SHARE = "Отправить подруге"
REFERRAL_BONUS_GRANTED = (
    "🎁 Подруга оплатила курс по твоей ссылке — тебе +{bonus_days} доступа!\n"
    "Теперь доступ действует до <b>{end}</b>."
)

# --- Reminders and expiry ------------------------------------------------------------------------

# Owner's answers p.6: 3 days before and on the last day, each with the renewal offer (30 days, 550 Kc).
# {days} and {price} come from the person's actual offer, so someone who never paid isn't promised 550.
REMIND_BEFORE = (
    "⏳ Доступ к курсу Booty Mamy закроется <b>{end}</b> — через {days_left}.\n"
    "\n"
    "Продли доступ на {days} всего за <b>{price}</b> — новые дни добавятся к текущей дате окончания."
)
REMIND_TODAY = (
    "⏳ Сегодня, <b>{end}</b>, доступ к курсу Booty Mamy закрывается.\n"
    "\n"
    "Продли его на {days} всего за <b>{price}</b>, чтобы остаться в канале с тренировками."
)
ACCESS_EXPIRED = (
    "Доступ к курсу Booty Mamy закончился {end}, поэтому бот убрал тебя из канала с тренировками.\n"
    "\n"
    "Вернуться можно в любой момент: {days} за <b>{price}</b>, после оплаты вход в канал откроется снова."
)
BTN_EXTEND_ACCESS = "Продлить доступ"
ACCESS_REVOKED = "Доступ к курсу Booty Mamy отключён. Если это ошибка — напиши в поддержку @{support}."

# --- Channel join requests ------------------------------------------------------------------------

JOIN_DECLINED = (
    "Вход в канал с тренировками открывается после оплаты курса.\n"
    "Если ты уже оплатила, а заявку отклонило — напиши в поддержку @{support}."
)

# --- Service messages -----------------------------------------------------------------------------

UNKNOWN_INPUT = "Я не понимаю это сообщение 🙂 Выбери пункт в меню ниже или напиши в поддержку @{support}."
CANCELLED = "Отменено. Возвращаю в меню."
NOTHING_TO_CANCEL = "Отменять нечего — ты в главном меню."
STALE_BUTTON = "Эта кнопка устарела — открываю актуальный экран."
ERROR_GENERIC = "Что-то пошло не так. Попробуй ещё раз — если не выйдет, напиши в поддержку @{support}."
PAYSUPPORT = (
    "Проблема с оплатой? Напиши в поддержку @{support}: опиши, что случилось, "
    "и приложи скриншот или чек — так разберёмся быстрее."
)

# --- Days, Russian plural -------------------------------------------------------------------------

DAY_FORMS = ("день", "дня", "дней")

# --- Admin (only for ADMIN_IDS) -------------------------------------------------------------------

ADMIN_HOME = (
    "<b>Админка Booty Mamy</b>\n"
    "\n"
    "<b>Оплаты за {period_name}</b>: {count}\n"
    "Выручка: {revenue}\n"
    "\n"
    "Активных доступов: {active}\n"
    "Истекают в ближайшие {remind_days}: {expiring_count}\n"
    "{expiring}\n"
    "<b>Команды</b>\n"
    "/find @username или ID — карточка покупательницы\n"
    "/grant ID дней — выдать или продлить доступ\n"
    "/setend ID ДД.ММ.ГГГГ — поставить дату окончания\n"
    "/revoke ID — отозвать доступ\n"
    "/broadcast — рассылка"
)
ADMIN_PERIOD_NAMES = {"7": "7 дней", "30": "30 дней", "all": "всё время"}
ADMIN_BTN_PERIOD = {"7": "7 дней", "30": "30 дней", "all": "Всё время"}
ADMIN_BTN_BROADCAST = "Рассылка"
ADMIN_NO_REVENUE = "0"
ADMIN_EXPIRING_ROW = "• {who} — до {end}"
ADMIN_EXPIRING_NONE = "• никого"

ADMIN_USER_CARD = (
    "<b>{name}</b> {username}\n"
    "ID: <code>{user_id}</code>\n"
    "Статус: {status}\n"
    "Начало: {start}\n"
    "Окончание: {end}\n"
    "Оплат: {payments}\n"
    "Пригласила: {referrer}"
)
ADMIN_STATUS_ACTIVE = "активен"
ADMIN_STATUS_INACTIVE = "не активен"
ADMIN_BTN_ADD_DAYS = "+{days} дн."
ADMIN_BTN_REVOKE = "Отозвать доступ"
ADMIN_NOT_FOUND = "Покупательница «{query}» не найдена. Поиск идёт по @username или числовому ID — человек должен хотя бы раз открыть бота."
ADMIN_USAGE_FIND = "Как искать: /find @username или /find 123456789"
ADMIN_USAGE_GRANT = "Как выдать: /grant 123456789 37 — добавит 37 дней к текущей дате окончания (или от сегодня)."
ADMIN_USAGE_SETEND = "Как поставить дату: /setend 123456789 31.12.2026 — доступ до конца этого дня."
ADMIN_USAGE_REVOKE = "Как отозвать: /revoke 123456789"
ADMIN_GRANTED = "Готово: доступ <code>{user_id}</code> теперь до <b>{end}</b>."
ADMIN_REVOKE_CONFIRM = "Отозвать доступ у <code>{user_id}</code> и убрать из канала сейчас?"
ADMIN_BTN_CONFIRM_REVOKE = "Да, отозвать"
ADMIN_BTN_CANCEL = "Отмена"
ADMIN_REVOKED = "Доступ <code>{user_id}</code> отозван, из канала убрана."
ADMIN_CANCELLED = "Отменено."

ADMIN_BROADCAST_CHOOSE = "<b>Рассылка</b>\nКому отправить?"
ADMIN_BROADCAST_AUDIENCE = {"all": "Всем", "active": "Только активным", "expired": "Только истёкшим"}
ADMIN_BROADCAST_ASK_TEXT = (
    "Аудитория: <b>{audience}</b> ({count} чел.)\n"
    "Пришли сообщение для рассылки — текст, фото или видео с подписью. /cancel — отменить."
)
ADMIN_BROADCAST_PREVIEW = "Вот так получат <b>{count}</b> чел. ({audience}). Отправляем?"
ADMIN_BTN_SEND = "Отправить"
ADMIN_BROADCAST_SENDING = "Отправляю рассылку ({audience})… Итог пришлю отдельным сообщением."
ADMIN_BROADCAST_DONE = "Рассылка закончена: доставлено {sent}, не доставлено {failed}."
ADMIN_BROADCAST_EMPTY = "В этой аудитории пока никого нет."

ADMIN_NEW_PAYMENT = (
    "💰 <b>Новая оплата</b>\n"
    "{who}\n"
    "Сумма: {amount} ({provider}){discount}\n"
    "Доступ до: {end}"
)
ADMIN_NEW_PAYMENT_DISCOUNT = ", скидка по приглашению"
ADMIN_PAYMENT_MISMATCH = "⚠️ Оплата {provider} <code>{payment_id}</code> не совпала с заказом ({reason}). Доступ не выдан, проверь вручную."
ADMIN_ERROR = "⚠️ Ошибка в боте: {error}"
