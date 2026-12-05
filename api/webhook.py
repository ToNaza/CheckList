import os
import re
import json
import time
import requests
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler

BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN')
API_URL = f'https://api.telegram.org/bot{BOT_TOKEN}'

# Для команды /reset_setting (те же переменные, что уже заданы в Vercel для загрузки фото)
SUPABASE_URL = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
SUPABASE_KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')

# ============================================================
# ПОДДЕРЖКА: /message -> сообщение пользователя уходит в чат поддержки,
# ответ (reply) на него в этом чате приходит пользователю в личку.
# Состояние («пишет в поддержку», «заблокирован») хранится в таблице support_users.
# ============================================================
SUPPORT_CHAT_ID = int(os.environ.get('SUPPORT_CHAT_ID') or -5387209774)
SUPPORT_TABLE = 'support_users'
SUPPORT_MAX_LEN = 3000

# Тексты для пользователя: на языке чата (его человек выбирает при /start или в /help).
# Если язык ещё не выбран (старые пользователи) — показываем обе версии.
TEXTS = {
    'prompt': {
        'ua': 'Напишіть своє звернення до техпідтримки, і ми найближчим часом відповімо на нього.',
        'en': 'Write your message to tech support and we will reply as soon as possible.',
        'be': 'Напішыце сваё звяртанне да тэхпадтрымкі, і мы як мага хутчэй адкажам на яго.',
    },
    'stop_label': {'ua': 'Зупинити зв’язок', 'en': 'Stop', 'be': 'Спыніць сувязь'},
    'sent': {'ua': 'Надіслано ✅ Ми відповімо вам тут.', 'en': 'Sent ✅ We will reply here.', 'be': 'Адпраўлена ✅ Мы адкажам вам тут.'},
    'stopped': {
        'ua': 'Зв’язок зупинено. Щоб написати знову, надішліть /message',
        'en': 'Contact stopped. To write again, send /message',
        'be': 'Сувязь спынена. Каб напісаць зноў, адпраўце /message',
    },
    'blocked': {
        'ua': 'Ви заблоковані й не можете писати в підтримку.',
        'en': 'You are blocked and cannot write to support.',
        'be': 'Вы заблакіраваныя і не можаце пісаць у падтрымку.',
    },
    'only_text': {
        'ua': 'Підтримка приймає лише текстові повідомлення.',
        'en': 'Support accepts text messages only.',
        'be': 'Падтрымка прымае толькі тэкставыя паведамленні.',
    },
    'error': {
        'ua': 'Тимчасова помилка. Спробуйте ще раз пізніше.',
        'en': 'Temporary error. Please try again later.',
        'be': 'Часовая памылка. Паспрабуйце яшчэ раз пазней.',
    },
    'reply_header': {'ua': '💬 Підтримка:\n\n', 'en': '💬 Support:\n\n', 'be': '💬 Падтрымка:\n\n'},
    'reset_ok': {
        'ua': 'Налаштування скинуто ✅\nЗастосунок знову запитає мову (і запропонує навчання), коли ви наступного разу його відкриєте.',
        'en': 'Settings reset ✅\nThe app will ask for the language again (and offer the tour) next time you open it.',
        'be': 'Налады скінуты ✅\nДадатак зноў спытае мову (і прапануе навучанне), калі вы наступны раз яго адкрыеце.',
    },
    'reset_fail': {
        'ua': 'Не вдалося скинути налаштування. Спробуйте пізніше.',
        'en': 'Could not reset the settings. Please try again later.',
        'be': 'Не атрымалася скінуць налады. Паспрабуйце пазней.',
    },
}


def tx(name, lang=None):
    """Текст на языке lang ('ua' / 'en'); если язык неизвестен — обе версии подряд."""
    d = TEXTS[name]
    if lang in d:
        return d[lang]
    if name == 'stop_label':
        return f"{d['ua']} / {d['en']}"
    if name == 'reply_header':
        return '💬 Підтримка / Support:\n\n'
    return f"{d['ua']}\n{d['en']}"


SUPPORT_PROMPT_TEXT = tx('prompt')
SUPPORT_STOP_LABEL = tx('stop_label')
SUPPORT_SENT_TEXT = tx('sent')
SUPPORT_STOPPED_TEXT = tx('stopped')
SUPPORT_BLOCKED_TEXT = tx('blocked')
SUPPORT_ONLY_TEXT = tx('only_text')
SUPPORT_ERROR_TEXT = tx('error')
SUPPORT_REPLY_HEADER = tx('reply_header')
BLOCK_LABEL = '🚫 Заблокувати'
UNBLOCK_LABEL = '✅ Розблокувати'

# ============================================================
# РАССЫЛКА: в чате поддержки /news -> следующее сообщение админа уходит всем пользователям бота.
# Получатели: все, кто писал боту (bot_users) + все, кто открывал мини-апп (user_settings).
# ============================================================
NEWS_EXPIRES_MIN = 15          # сколько ждём сообщение после /news
BROADCAST_BATCH = 20           # сообщений за «такт» (лимит Telegram — около 30 в секунду)
BROADCAST_PAUSE = 1.0          # пауза между тактами, секунд
BROADCAST_WORKERS = 10
BROADCAST_TIME_LIMIT = 50      # секунд; если не успели — останавливаемся и честно пишем, сколько осталось

NEWS_ARMED_TEXT = (
    '📣 Наступне ваше повідомлення в цьому чаті буде надіслано всім користувачам бота.\n'
    'Підійде текст, фото, відео або файл. Скасувати: /news_cancel\n\n'
    'Якщо бот не бачить звичайні повідомлення в групі, зробіть його адміністратором чату '
    'або надішліть розсилку відповіддю (reply) на це повідомлення.'
)
NEWS_CANCELLED_TEXT = 'Розсилку скасовано.'
NEWS_NOT_ADMIN_TEXT = 'Розсилку можуть запускати лише адміністратори цього чату.'
NEWS_ERROR_TEXT = 'Не вдалося підготувати розсилку (помилка бази). Спробуйте пізніше.'

RESET_OK_TEXT = tx('reset_ok')
RESET_FAIL_TEXT = tx('reset_fail')

HELP_TEXT = {
    'en': """<b>Help</b>

Welcome, you have opened the application guide.
Let's start with the basics:
• Creating an entry: To create an entry, tap the green plus icon in the bottom right corner. A window with a form will open, where you can fill in all the necessary details. Please note: price changes will only be visible once you open the entry.
• Viewing an entry: Tap once on a created entry to open the link you added.
• Editing an entry: Editing is done by switching modes. Hold down the plus button used to open the creation window to switch to edit mode; hold it down again to exit this mode. To edit entries, tap once on the desired entry to open the editing window.
• Editing an entry (groups): Groups are used to organize items in one place. To create a group, tap the Group (optional) field when creating or editing an entry. If you have already created a group and want to add an entry to it, tap this field and select the desired one from the dropdown list.

Other features of the mini-app:
• Bottom panel: To the left of the plus button, you can see two values: gray and green. Green represents the total sum of all selected entries. Gray shows the total number of entries currently visible on your screen (depending on active filters).
• Filters: You can choose what to display right now by tapping the icon in the top right corner, which opens three filter options:
Block type: All, groups, or single items.
Price range: Enter the minimum price in the first field and the maximum in the second.
Classic sorting: By price or alphabetically (determining what appears first and last).
• Dragging blocks: You can also rearrange all blocks however you like. Simply hold down the desired entry and drag it to where you want it to appear in the list.
• Sharing the list: You also can share your wishlist with other people by tapping Share in the top left corner. You can exclude certain entries you don't want to share by tapping on them (or tap them a second time if you change your mind). After that, tap Share again to get the link.""",

    'ua': """<b>Довідка</b>

Вітаю, ви відкрили гайд із користування застосунком.
Почнімо з бази:
• Створення запису: Щоб створити запис, натисніть на зелений плюсик у правому нижньому куті — відкриється вікно з формою, де ви зможете заповнити всі потрібні дані. Але майте на увазі: зміни у ціні ви зможете помітити лише тоді, коли відкриєте свій запис.
• Перегляд запису: Натисніть 1 раз на створений запис, аби відкрити посилання, яке ви додали.
• Редагування запису: Редагування відбувається за допомогою перемикання режимів. Затисніть плюсик, яким відкривали вікно створення запису, й таким чином перейдіть у режим редагування. Аби вийти з нього, знову затисніть той самий плюсик. Щоб редагувати записи, натисніть 1 раз на потрібний — вам відкриється вікно редагування.
• Редагування запису (групи): Групи потрібні, щоб зібрати товари в одному місці. Щоб створити групу, під час створення чи редагування запису натисніть на поле Group (optional). А якщо ви вже створили групу й бажаєте додати до неї запис, затисніть це поле й виберіть потрібну зі спадного списку.

Інші можливості міні-застосунку:
• Нижня панель: Лівіше від плюсика ви можете бачити два значення — сіре й зелене. Зелене — це загальна сума всіх вибраних записів. Сіре — це загальна кількість записів, які ви бачите на екрані (залежно від установлених фільтрів).
• Фільтри: Ви можете вибрати, що саме відображати прямо зараз. Натисніть на віконце у правому верхньому куті, і вам відкриється вибір трьох фільтрів:
Тип блоків: Усі, групи або поодинокі.
Цінова категорія: у першому полі вказуєте від якої ціни, у другому — до якої.
Класичне сортування: за ціною або за літерами (що буде стояти першим, а що — останнім).
• Перетягування блоків: Ви також можете розставити всі блоки так, як вам зручно. Для цього всього лише потрібно затиснути потрібний запис і перетягнути його туди, де ви хочете його бачити у списку.
• Поділитись списком: Ви також можете ділитись своїми побажаннями з іншими людьми — для цього натисніть Share у лівому верхньому куті. Ви можете прибрати деякі записи, якими не бажаєте ділитись, натиснувши на них (або повторно натиснувши на запис, якщо передумали). Після цього натисніть Share ще раз, щоб отримати посилання.""",

    'be': """<b>Даведка</b>

Вітаю, вы адкрылі гайд па карыстанні дадаткам.
Пачнём з асновы:
• Стварэнне запісу: Каб стварыць запіс, націсніце на зялёны плюсік у правым ніжнім куце — адкрыецца акно з формай, дзе вы зможаце запоўніць усе патрэбныя даныя. Але майце на ўвазе: змены ў цане вы зможаце заўважыць толькі тады, калі адкрыеце свой запіс.
• Прагляд запісу: Націсніце 1 раз на створаны запіс, каб адкрыць спасылку, якую вы дадалі.
• Рэдагаванне запісу: Рэдагаванне адбываецца з дапамогай пераключэння рэжымаў. Заціснеце плюсік, якім адкрывалі акно стварэння запісу, і такім чынам перайдзіце ў рэжым рэдагавання. Каб выйсці з яго, зноў заціснеце той жа плюсік. Каб рэдагаваць запісы, націсніце 1 раз на патрэбны — вам адкрыецца акно рэдагавання.
• Рэдагаванне запісу (групы): Групы патрэбныя, каб сабраць тавары ў адным месцы. Каб стварыць групу, падчас стварэння ці рэдагавання запісу націсніце на поле «Група (неабавязкова)». А калі вы ўжо стварылі групу і жадаеце дадаць да яе запіс, заціснеце гэтае поле і абярыце патрэбную са спадарожнага спіса.

Іншыя магчымасці міні-дадатку:
• Ніжняя панэль: Левей ад плюсіка вы можаце бачыць два значэнні — шэрае і зялёнае. Зялёнае — гэта агульная сума ўсіх выбраных запісаў. Шэрае — гэта агульная колькасць запісаў, якія вы бачыце на экране (у залежнасці ад усталяваных фільтраў).
• Фільтры: Вы можаце абраць, што менавіта паказваць прама зараз. Націсніце на акенца ў правым верхнім куце, і вам адкрыецца выбар трох фільтраў:
Тып блокаў: Усе, групы або асобныя.
Цэнавая катэгорыя: у першым полі ўказваеце ад якой цаны, у другім — да якой.
Класічнае сартаванне: па цане або па літарах (што будзе стаяць першым, а што — апошнім).
• Перацягванне блокаў: Вы таксама можаце расставіць усе блокі так, як вам зручна. Для гэтага ўсяго толькі трэба заціснуць патрэбны запіс і перацягнуць яго туды, дзе вы хочаце бачыць яго ў спісе.
• Падзяліцца спісам: Вы таксама можаце дзяліцца сваімі пажаданнямі з іншымі людзьмі — для гэтага націсніце «Падзяліцца» ў левым верхнім куце. Вы можаце прыбраць некаторыя запісы, якімі не жадаеце дзяліцца, націснуўшы на іх (або паўторна націснуўшы на запіс, калі перадумалі). Пасля гэтага націсніце «Падзяліцца» яшчэ раз, каб атрымаць спасылку.""",
}

# Что бот пишет, пока язык ещё не выбран
CHOOSE_LANGUAGE_TEXT = 'Choose a language / Оберіть мову / Абярыце мову'

LANGUAGES = [
    ('en', 'EN'),
    ('ua', 'UA'),
    ('be', 'BE'),
]

# ----- первый запуск (/start): выбор языка чата -> сообщение заменяется короткой памяткой по командам -----
GUIDE_TEXT = {
    'ua': (
        'Напишіть /help щоб отримати текстовий гайд по застосунку.\n'
        'Напишіть /message щоб зв’язатись із підтримкою.\n'
        'Напишіть /reset_setting щоб скинути налаштування в міні застосунку.'
    ),
    'en': (
        'Send /help to get a text guide to the app.\n'
        'Send /message to contact support.\n'
        'Send /reset_setting to reset the settings in the mini app.'
    ),
    'be': (
        'Напішыце /help, каб атрымаць тэкставы гайд па дадатку.\n'
        'Напішыце /message, каб звязацца з падтрымкай.\n'
        'Напішыце /reset_setting, каб скінуць налады ў міні-дадатку.'
    ),
}
CHAT_LANG_PROMPT = 'Оберіть мову / Choose a language / Абярыце мову'
CHAT_LANG_BUTTONS = [('ua', 'Українська'), ('en', 'English'), ('be', 'Беларуская')]


def chat_lang_keyboard():
    return {'inline_keyboard': [[{'text': label, 'callback_data': f'chatlang:{code}'} for code, label in CHAT_LANG_BUTTONS]]}


def send_chat_language_prompt(chat_id):
    return requests.post(f'{API_URL}/sendMessage', json={
        'chat_id': chat_id,
        'text': CHAT_LANG_PROMPT,
        'reply_markup': chat_lang_keyboard(),
    })


def edit_to_guide(chat_id, message_id, lang):
    """Заменяет сообщение с выбором языка на памятку (без кнопок)."""
    return requests.post(f'{API_URL}/editMessageText', json={
        'chat_id': chat_id,
        'message_id': message_id,
        'text': GUIDE_TEXT[lang],
    })


def build_keyboard(active=None):
    """Кнопки EN | UA. У выбранного языка стоит галочка."""
    buttons = []
    for code, label in LANGUAGES:
        text = f'✓ {label}' if code == active else label
        buttons.append({'text': text, 'callback_data': f'help:{code}'})
    return {'inline_keyboard': [buttons]}


def send_language_choice(chat_id):
    requests.post(f'{API_URL}/sendMessage', json={
        'chat_id': chat_id,
        'text': CHOOSE_LANGUAGE_TEXT,
        'reply_markup': build_keyboard(),
    })


def get_chat_lang(user_id):
    """Язык чата пользователя ('ua' / 'en') или None, если ещё не выбран / база недоступна."""
    if not sb_enabled() or not user_id:
        return None
    try:
        resp = requests.get(
            f'{SUPABASE_URL}/rest/v1/bot_users',
            params={'user_id': f'eq.{user_id}', 'select': 'lang'},
            headers=_sb_headers(),
        )
        rows = resp.json() if resp.ok else []
        lang = rows[0].get('lang') if rows else None
        return lang if lang in HELP_TEXT else None
    except Exception as e:
        print('get_chat_lang failed:', e)
        return None


def set_chat_lang(user_id, lang):
    """Запоминает язык чата (lang=None — сбрасывает). Ошибка не ломает ответ бота."""
    if not sb_enabled() or not user_id:
        return
    try:
        requests.post(
            f'{SUPABASE_URL}/rest/v1/bot_users',
            params={'on_conflict': 'user_id'},
            headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
            json={'user_id': str(user_id), 'lang': lang, 'blocked_bot': False,
                  'updated_at': datetime.now(timezone.utc).isoformat()},
        )
    except Exception as e:
        print('set_chat_lang failed:', e)


def send_help(chat_id, lang):
    """Справка сразу на языке чата (без повторного выбора языка)."""
    payload = {'chat_id': chat_id, 'text': HELP_TEXT[lang], 'parse_mode': 'HTML', 'disable_web_page_preview': True}
    resp = requests.post(f'{API_URL}/sendMessage', json=payload)
    if not resp.ok and 'parse entities' in resp.text:
        payload.pop('parse_mode')
        requests.post(f'{API_URL}/sendMessage', json=payload)


def edit_to_help_text(chat_id, message_id, lang):
    """Заменяет сообщение с выбором языка на текст справки (кнопки остаются — язык можно переключить)."""
    payload = {
        'chat_id': chat_id,
        'message_id': message_id,
        'text': HELP_TEXT[lang],
        'parse_mode': 'HTML',
        'disable_web_page_preview': True,
        'reply_markup': build_keyboard(lang),
    }
    resp = requests.post(f'{API_URL}/editMessageText', json=payload)

    # Если в тексте сломана HTML-разметка — отправляем тот же текст без разметки
    if not resp.ok and 'parse entities' in resp.text:
        payload.pop('parse_mode')
        resp = requests.post(f'{API_URL}/editMessageText', json=payload)

    # «message is not modified» (нажали уже выбранный язык) — это нормально
    if not resp.ok and 'not modified' not in resp.text:
        print('editMessageText failed:', resp.text)


def answer_callback(callback_query_id):
    requests.post(f'{API_URL}/answerCallbackQuery', json={
        'callback_query_id': callback_query_id
    })


def command_of(text):
    # '/help' и '/help@имя_бота' (так команда приходит в группах) -> '/help'
    first_word = text.strip().split()[0] if text and text.strip() else ''
    return first_word.split('@')[0]


def is_help_command(text):
    return command_of(text) == '/help'


def is_start_command(text):
    return command_of(text) == '/start'


def is_message_command(text):
    return command_of(text) == '/message'


def is_reset_command(text):
    return command_of(text) in ('/reset_setting', '/reset_settings')


def reset_user_settings(user_id):
    """Удаляет сохранённые настройки пользователя (язык, «больше не показывать»). True — если получилось."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        print('reset_setting: SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set')
        return False
    resp = requests.delete(
        f'{SUPABASE_URL}/rest/v1/user_settings',
        params={'user_id': f'eq.{user_id}'},
        headers={'apikey': SUPABASE_KEY, 'Authorization': f'Bearer {SUPABASE_KEY}'},
    )
    if not resp.ok:
        print('reset_setting failed:', resp.text)
    return bool(resp.ok)


def send_text(chat_id, text, reply_markup=None):
    payload = {'chat_id': chat_id, 'text': text}
    if reply_markup:
        payload['reply_markup'] = reply_markup
    return requests.post(f'{API_URL}/sendMessage', json=payload)


# ----- хранилище состояния поддержки (Supabase, service_role) -----
def _sb_headers(extra=None):
    h = {'apikey': SUPABASE_KEY, 'Authorization': f'Bearer {SUPABASE_KEY}'}
    h.update(extra or {})
    return h


def support_get(user_id):
    """Строка support_users или {} (нет записи). Бросает исключение, если база недоступна."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError('SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set')
    resp = requests.get(
        f'{SUPABASE_URL}/rest/v1/{SUPPORT_TABLE}',
        params={'user_id': f'eq.{user_id}', 'select': '*'},
        headers=_sb_headers(),
    )
    if not resp.ok:
        raise RuntimeError(f'support_get failed: {resp.text}')
    rows = resp.json()
    return rows[0] if rows else {}


def support_set(user_id, **fields):
    """Создаёт или обновляет только переданные поля строки пользователя."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError('SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set')
    row = {'user_id': str(user_id), **fields}
    resp = requests.post(
        f'{SUPABASE_URL}/rest/v1/{SUPPORT_TABLE}',
        params={'on_conflict': 'user_id'},
        headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
        json=row,
    )
    if not resp.ok:
        raise RuntimeError(f'support_set failed: {resp.text}')


# ----- подсказки для чата поддержки -----
def who_is(user):
    """'@nick (Имя Фамилия)' / 'Имя Фамилия' / 'без имени'"""
    name = ' '.join(x for x in [user.get('first_name'), user.get('last_name')] if x).strip()
    nick = f"@{user['username']}" if user.get('username') else ''
    if nick and name:
        return f'{nick} ({name})'
    return nick or name or 'без імені'


# ----- пользователи бота и рассылка -----
def sb_enabled():
    return bool(SUPABASE_URL and SUPABASE_KEY)


def register_user(user_id):
    """Запоминаем, что человек писал боту (для рассылки). Любая ошибка здесь не должна ломать ответ бота."""
    if not sb_enabled() or not user_id:
        return
    try:
        requests.post(
            f'{SUPABASE_URL}/rest/v1/bot_users',
            params={'on_conflict': 'user_id'},
            headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
            json={'user_id': str(user_id), 'blocked_bot': False,
                  'updated_at': datetime.now(timezone.utc).isoformat()},
        )
    except Exception as e:
        print('register_user failed:', e)


def mark_unreachable(user_id):
    """Человек заблокировал бота / удалил аккаунт — больше не пытаемся слать ему рассылку (пока он сам не напишет)."""
    try:
        requests.post(
            f'{SUPABASE_URL}/rest/v1/bot_users',
            params={'on_conflict': 'user_id'},
            headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
            json={'user_id': str(user_id), 'blocked_bot': True,
                  'updated_at': datetime.now(timezone.utc).isoformat()},
        )
    except Exception as e:
        print('mark_unreachable failed:', e)


def fetch_column(table, column='user_id', extra=None):
    """Все значения колонки (постранично по 1000). Бросает исключение при ошибке базы."""
    out, offset = [], 0
    while True:
        params = {'select': column, 'order': column, 'limit': 1000, 'offset': offset}
        params.update(extra or {})
        resp = requests.get(f'{SUPABASE_URL}/rest/v1/{table}', params=params, headers=_sb_headers())
        if not resp.ok:
            raise RuntimeError(f'fetch {table} failed: {resp.text}')
        rows = resp.json()
        out.extend(r[column] for r in rows)
        if len(rows) < 1000:
            return out
        offset += 1000


def get_recipients():
    """Числовые Telegram id: писавшие боту + открывавшие мини-апп, минус заблокировавшие бота."""
    ids = set(fetch_column('bot_users', extra={'blocked_bot': 'eq.false'}))
    ids |= set(fetch_column('user_settings'))
    stopped = set(fetch_column('bot_users', extra={'blocked_bot': 'eq.true'}))
    return sorted(int(i) for i in ids - stopped if str(i).isdigit() and int(i) > 0)


def is_chat_admin(chat_id, user_id):
    resp = requests.post(f'{API_URL}/getChatMember', json={'chat_id': chat_id, 'user_id': user_id})
    if not resp.ok:
        return False
    return (resp.json().get('result') or {}).get('status') in ('creator', 'administrator')


def arm_news(admin_id):
    resp = requests.post(
        f'{SUPABASE_URL}/rest/v1/news_pending',
        params={'on_conflict': 'admin_id'},
        headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
        json={'admin_id': str(admin_id), 'armed_at': datetime.now(timezone.utc).isoformat()},
    )
    if not resp.ok:
        raise RuntimeError(f'arm_news failed: {resp.text}')


def take_news_slot(admin_id):
    """Атомарно снимает «взведённое» состояние. True — только одному вызову и только если /news был не позже NEWS_EXPIRES_MIN минут назад.
    Благодаря этому повторная доставка того же апдейта Telegram не приведёт ко второй рассылке."""
    if not sb_enabled() or not admin_id:
        return False
    try:
        resp = requests.delete(
            f'{SUPABASE_URL}/rest/v1/news_pending',
            params={'admin_id': f'eq.{admin_id}'},
            headers=_sb_headers({'Prefer': 'return=representation'}),
        )
        if not resp.ok:
            return False
        rows = resp.json()
        if not rows:
            return False
        armed_at = datetime.fromisoformat(rows[0]['armed_at'].replace('Z', '+00:00'))
        return datetime.now(timezone.utc) - armed_at <= timedelta(minutes=NEWS_EXPIRES_MIN)
    except Exception as e:
        print('take_news_slot failed:', e)
        return False


def send_news_to(user_id, from_chat_id, message_id):
    """'ok' | 'unreachable' (заблокировал бота и т.п.) | 'error'. Копируем сообщение как есть: текст, форматирование, фото, файлы."""
    payload = {'chat_id': user_id, 'from_chat_id': from_chat_id, 'message_id': message_id}
    for attempt in range(2):
        resp = requests.post(f'{API_URL}/copyMessage', json=payload)
        if resp.ok:
            return 'ok'
        try:
            data = resp.json()
        except Exception:
            data = {}
        code = data.get('error_code')
        if code == 429 and attempt == 0:
            time.sleep(min((data.get('parameters') or {}).get('retry_after', 1), 5))
            continue
        if code in (400, 403):
            return 'unreachable'
        print('copyMessage failed:', user_id, resp.text[:200])
        return 'error'
    return 'error'


def run_broadcast(message):
    chat_id = message['chat']['id']
    try:
        ids = get_recipients()
    except Exception as e:
        print('get_recipients failed:', e)
        send_text(chat_id, NEWS_ERROR_TEXT)
        return
    if not ids:
        send_text(chat_id, 'Немає кого сповіщати: у базі ще нема користувачів.')
        return

    started = time.time()
    done = ok = unreachable = errors = 0
    stopped_early = False
    with ThreadPoolExecutor(max_workers=BROADCAST_WORKERS) as pool:
        for i in range(0, len(ids), BROADCAST_BATCH):
            if time.time() - started > BROADCAST_TIME_LIMIT:
                stopped_early = True
                break
            batch = ids[i:i + BROADCAST_BATCH]
            results = list(pool.map(lambda uid: (uid, send_news_to(uid, chat_id, message['message_id'])), batch))
            for uid, res in results:
                done += 1
                if res == 'ok':
                    ok += 1
                elif res == 'unreachable':
                    unreachable += 1
                    mark_unreachable(uid)
                else:
                    errors += 1
            if i + BROADCAST_BATCH < len(ids) and BROADCAST_PAUSE:
                time.sleep(BROADCAST_PAUSE)

    lines = [f'📣 Розсилку завершено: доставлено {ok} з {len(ids)}.']
    if unreachable:
        lines.append(f'Недоступні (заблокували бота або не запускали його): {unreachable}. Їм більше не надсилатиму.')
    if errors:
        lines.append(f'Помилки відправки: {errors}.')
    if stopped_early:
        lines.append(f'⚠️ Зупинено за лімітом часу: не оброблено {len(ids) - done}.')
    send_text(chat_id, '\n'.join(lines))


def start_news(message):
    user_id = (message.get('from') or {}).get('id')
    chat_id = message['chat']['id']
    if not user_id or not is_chat_admin(chat_id, user_id):
        send_text(chat_id, NEWS_NOT_ADMIN_TEXT)
        return
    try:
        arm_news(user_id)
    except Exception as e:
        print('start_news failed:', e)
        send_text(chat_id, NEWS_ERROR_TEXT)
        return
    send_text(chat_id, NEWS_ARMED_TEXT)


def cancel_news(message):
    user_id = (message.get('from') or {}).get('id')
    if take_news_slot(user_id):
        send_text(message['chat']['id'], NEWS_CANCELLED_TEXT)


def handle_support_chat_message(message):
    """Чат поддержки: /news, /news_cancel, рассылка следующим сообщением и ответы пользователям."""
    text = message.get('text') or ''
    command = command_of(text)
    if command == '/news':
        start_news(message)
        return
    if command == '/news_cancel':
        cancel_news(message)
        return
    if text.startswith('/'):
        return

    replied = message.get('reply_to_message') or {}
    is_ticket_reply = bool((replied.get('from') or {}).get('is_bot') and re.search(r'ID:\s*\d+', replied.get('text') or ''))
    sender = message.get('from') or {}
    if not is_ticket_reply and not sender.get('is_bot') and take_news_slot(sender.get('id')):
        run_broadcast(message)
        return
    if replied:
        handle_support_reply(message)


def block_keyboard(user_id, blocked=False):
    label, action = (UNBLOCK_LABEL, 'unblock') if blocked else (BLOCK_LABEL, 'block')
    return {'inline_keyboard': [[{'text': label, 'callback_data': f'support:{action}:{user_id}'}]]}


def support_stop_keyboard(lang=None):
    return {'inline_keyboard': [[{'text': tx('stop_label', lang), 'callback_data': 'support:stop'}]]}


def start_support(message):
    chat_id = message['chat']['id']
    user = message.get('from') or {}
    user_id = user.get('id') or chat_id
    lang = get_chat_lang(user_id)
    try:
        row = support_get(user_id)
        if row.get('blocked'):
            send_text(chat_id, tx('blocked', lang))
            return
        support_set(user_id, active=True, username=who_is(user))
    except Exception as e:
        print('start_support failed:', e)
        send_text(chat_id, tx('error', lang))
        return
    send_text(chat_id, tx('prompt', lang), reply_markup=support_stop_keyboard(lang))


def forward_to_support(message):
    """Сообщение пользователя -> чат поддержки (если пользователь в режиме обращения и не заблокирован)."""
    chat_id = message['chat']['id']
    user = message.get('from') or {}
    user_id = user.get('id') or chat_id
    try:
        row = support_get(user_id)
    except Exception as e:
        print('forward_to_support: state lookup failed:', e)
        return
    if row.get('blocked') or not row.get('active'):
        return  # обычная болтовня с ботом или заблокированный — игнорируем

    lang = get_chat_lang(user_id)
    text = message.get('text')
    if not text:
        send_text(chat_id, tx('only_text', lang))
        return
    body = text if len(text) <= SUPPORT_MAX_LEN else text[:SUPPORT_MAX_LEN] + '…'
    resp = send_text(
        SUPPORT_CHAT_ID,
        f'📩 {who_is(user)} · ID: {user_id}\n\n{body}',
        reply_markup=block_keyboard(user_id),
    )
    if resp.ok:
        send_text(chat_id, tx('sent', lang))
    else:
        print('forward_to_support: send failed:', resp.text)
        send_text(chat_id, tx('error', lang))


def handle_support_reply(message):
    """Ответ (reply) на сообщение бота в чате поддержки -> личное сообщение пользователю."""
    replied = message.get('reply_to_message') or {}
    if not (replied.get('from') or {}).get('is_bot'):
        return
    m = re.search(r'ID:\s*(\d+)', replied.get('text') or '')
    text = message.get('text')
    if not m or not text:
        return
    user_id = int(m.group(1))
    resp = send_text(user_id, tx('reply_header', get_chat_lang(user_id)) + text)
    if resp.ok:
        # галочка-реакция на ответ: доставлено (если реакции недоступны — не страшно)
        requests.post(f'{API_URL}/setMessageReaction', json={
            'chat_id': message['chat']['id'],
            'message_id': message['message_id'],
            'reaction': [{'type': 'emoji', 'emoji': '👍'}],
        })
    else:
        send_text(message['chat']['id'], f'⚠️ Не вдалося доставити відповідь користувачу {user_id}: {resp.text[:200]}')


def handle_support_callback(callback):
    data = callback.get('data', '')
    message = callback.get('message') or {}
    chat_id = (message.get('chat') or {}).get('id')

    if data == 'support:stop':
        user_id = (callback.get('from') or {}).get('id') or chat_id
        try:
            support_set(user_id, active=False)
        except Exception as e:
            print('support stop failed:', e)
            return
        requests.post(f'{API_URL}/editMessageText', json={
            'chat_id': chat_id,
            'message_id': message.get('message_id'),
            'text': tx('stopped', get_chat_lang(user_id)),
        })
        return

    # блокировка / разблокировка — только из чата поддержки
    parts = data.split(':')
    if len(parts) != 3 or parts[1] not in ('block', 'unblock') or not parts[2].isdigit():
        return
    if chat_id != SUPPORT_CHAT_ID:
        return
    action, user_id = parts[1], int(parts[2])
    blocked = action == 'block'
    try:
        support_set(user_id, blocked=blocked, active=False)
    except Exception as e:
        print('support block failed:', e)
        return
    status = '🚫 Заблоковано' if blocked else '✅ Розблоковано'
    requests.post(f'{API_URL}/editMessageText', json={
        'chat_id': chat_id,
        'message_id': message.get('message_id'),
        'text': f"{message.get('text', '')}\n\n{status}",
        'reply_markup': block_keyboard(user_id, blocked=blocked),
    })


def handle_update(update):
    message = update.get('message')
    if message:
        text = message.get('text') or ''
        chat = message.get('chat') or {}
        if chat.get('id') == SUPPORT_CHAT_ID:
            handle_support_chat_message(message)
            return
        if chat.get('type', 'private') == 'private':
            register_user((message.get('from') or {}).get('id') or chat.get('id'))
        uid = (message.get('from') or {}).get('id') or chat.get('id')
        if is_help_command(text):
            lang = get_chat_lang(uid) if chat.get('type', 'private') == 'private' else None
            if lang:
                send_help(message['chat']['id'], lang)
            else:
                send_language_choice(message['chat']['id'])
        elif is_start_command(text):
            if chat.get('type', 'private') == 'private':
                send_chat_language_prompt(chat['id'])
        elif is_message_command(text):
            if chat.get('type', 'private') == 'private':
                start_support(message)
        elif is_reset_command(text):
            user_id = (message.get('from') or {}).get('id') or message['chat']['id']
            lang = get_chat_lang(user_id)
            ok = reset_user_settings(user_id)
            send_text(message['chat']['id'], tx('reset_ok' if ok else 'reset_fail', lang))
            if ok and chat.get('type', 'private') == 'private':
                set_chat_lang(user_id, None)
                send_chat_language_prompt(chat['id'])  # язык чата тоже сброшен — спрашиваем заново
        elif not text.startswith('/') and chat.get('type', 'private') == 'private':
            forward_to_support(message)  # сработает только если человек в режиме обращения (/message)
        return

    callback = update.get('callback_query')
    if callback:
        data = callback.get('data', '')
        if (callback.get('message') or {}).get('chat', {}).get('type', 'private') == 'private':
            register_user((callback.get('from') or {}).get('id'))
        if data.startswith('support:'):
            handle_support_callback(callback)
        elif data.startswith('chatlang:'):
            lang = data.split(':', 1)[1]
            if lang in GUIDE_TEXT:
                set_chat_lang((callback.get('from') or {}).get('id'), lang)
                edit_to_guide(callback['message']['chat']['id'], callback['message']['message_id'], lang)
        elif data.startswith('help:'):
            lang = data.split(':', 1)[1]
            if lang in HELP_TEXT:
                set_chat_lang((callback.get('from') or {}).get('id'), lang)
                edit_to_help_text(
                    callback['message']['chat']['id'],
                    callback['message']['message_id'],
                    lang,
                )
        answer_callback(callback['id'])


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length)

        try:
            update = json.loads(body)
            handle_update(update)
        except Exception as e:
            print('Error handling update:', e)

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"ok": true}')