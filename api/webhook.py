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
    # ----- створення запису з посилання -----
    'draft_offer': {
        'ua': 'Бачу посилання 🔗\n{url}\n\nСтворити з нього запис у вашому Wishlist?',
        'en': 'I see a link 🔗\n{url}\n\nCreate a Wishlist record from it?',
        'be': 'Бачу спасылку 🔗\n{url}\n\nСтварыць з яе запіс у вашым Wishlist?',
    },
    'draft_declined': {'ua': 'Добре, запис не створюю.', 'en': 'OK, I will not create a record.', 'be': 'Добра, запіс не ствараю.'},
    'draft_cancelled': {'ua': 'Створення запису скасовано.', 'en': 'Record creation cancelled.', 'be': 'Стварэнне запісу скасавана.'},
    'draft_ask_title': {
        'ua': '1/5 · Як назвати запис? Напишіть коротку назву (до 50 символів).',
        'en': '1/5 · What should the record be called? Send a short title (up to 50 characters).',
        'be': '1/5 · Як назваць запіс? Напішыце кароткую назву (да 50 знакаў).',
    },
    'draft_ask_title_sug': {
        'ua': '1/5 · Як назвати запис?\nНа сторінці знайшов назву:\n«{title}»\nВізьміть її кнопкою або напишіть свою (до 50 символів).',
        'en': '1/5 · What should the record be called?\nI found this title on the page:\n“{title}”\nTap the button to use it or send your own (up to 50 characters).',
        'be': '1/5 · Як назваць запіс?\nНа старонцы знайшоў назву:\n«{title}»\nВазьміце яе кнопкай або напішыце сваю (да 50 знакаў).',
    },
    'draft_title_long': {
        'ua': 'Назва задовга ({n} символів), максимум 50. Скоротіть, будь ласка.',
        'en': 'The title is too long ({n} characters), the maximum is 50. Please shorten it.',
        'be': 'Назва задоўгая ({n} знакаў), максімум 50. Скараціце, калі ласка.',
    },
    'draft_ask_price': {
        'ua': '2/5 · Яка ціна за одну штуку? Напишіть число.',
        'en': '2/5 · What is the price per item? Send a number.',
        'be': '2/5 · Якая цана за адну штуку? Напішыце лік.',
    },
    'draft_ask_price_sug': {
        'ua': '2/5 · Яка ціна за одну штуку?\nНа сторінці знайшов ціну: {price}. Підтвердьте кнопкою або напишіть свою.',
        'en': '2/5 · What is the price per item?\nI found a price on the page: {price}. Confirm with the button or send your own.',
        'be': '2/5 · Якая цана за адну штуку?\nНа старонцы знайшоў цану: {price}. Пацвердзіце кнопкай або напішыце сваю.',
    },
    'draft_bad_number': {
        'ua': 'Це не схоже на число. Напишіть, наприклад, 1299 або 49.90.',
        'en': 'That does not look like a number. Send something like 1299 or 49.90.',
        'be': 'Гэта не падобна на лік. Напішыце, напрыклад, 1299 або 49.90.',
    },
    'draft_ask_qty': {
        'ua': '3/5 · Скільки штук? Напишіть ціле число.',
        'en': '3/5 · How many do you want? Send a whole number.',
        'be': '3/5 · Колькі штук? Напішыце цэлы лік.',
    },
    'draft_bad_qty': {
        'ua': 'Потрібне ціле число від 1 до 999.',
        'en': 'I need a whole number from 1 to 999.',
        'be': 'Патрэбны цэлы лік ад 1 да 999.',
    },
    'draft_ask_group': {
        'ua': '4/5 · Додати до групи? Оберіть наявну кнопкою, напишіть нову назву або натисніть «Без групи».',
        'en': '4/5 · Add it to a group? Pick an existing one, send a new name, or tap “No group”.',
        'be': '4/5 · Дадаць у групу? Абярыце існуючую кнопкай, напішыце новую назву або націсніце «Без групы».',
    },
    'draft_group_long': {
        'ua': 'Назва групи задовга, максимум 50 символів.',
        'en': 'The group name is too long, 50 characters max.',
        'be': 'Назва групы задоўгая, максімум 50 знакаў.',
    },
    'draft_ask_photo': {
        'ua': '5/5 · Надішліть фото для запису.',
        'en': '5/5 · Send a photo for the record.',
        'be': '5/5 · Адпраўце фота для запісу.',
    },
    'draft_not_photo': {
        'ua': 'Це не фото. Надішліть зображення або натисніть «Без фото».',
        'en': 'That is not a photo. Send an image or tap “No photo”.',
        'be': 'Гэта не фота. Адпраўце відарыс або націсніце «Без фота».',
    },
    'draft_done': {
        'ua': 'Готово ✅ Запис «{title}» додано.',
        'en': 'Done ✅ The record “{title}” has been added.',
        'be': 'Гатова ✅ Запіс «{title}» дададзены.',
    },
    'draft_done_photo_fail': {
        'ua': 'Фото зберегти не вдалося — запис додано без нього.',
        'en': 'Could not save the photo — the record was added without it.',
        'be': 'Фота захаваць не атрымалася — запіс дададзены без яго.',
    },
    'btn_yes': {'ua': 'Так, створити', 'en': 'Yes, create', 'be': 'Так, стварыць'},
    'btn_no': {'ua': 'Ні', 'en': 'No', 'be': 'Не'},
    'btn_cancel': {'ua': 'Скасувати', 'en': 'Cancel', 'be': 'Скасаваць'},
    'btn_skip': {'ua': 'Пропустити', 'en': 'Skip', 'be': 'Прапусціць'},
    'btn_use_title': {'ua': 'Взяти цю назву', 'en': 'Use this title', 'be': 'Узяць гэтую назву'},
    'btn_use_price': {'ua': 'Взяти {price}', 'en': 'Use {price}', 'be': 'Узяць {price}'},
    'btn_no_group': {'ua': 'Без групи', 'en': 'No group', 'be': 'Без групы'},
    'btn_photo_link': {'ua': 'Фото зі сторінки', 'en': 'Photo from the page', 'be': 'Фота са старонкі'},
    'btn_no_photo': {'ua': 'Без фото', 'en': 'No photo', 'be': 'Без фота'},
    'btn_open_app': {'ua': 'Відкрити Wishlist', 'en': 'Open Wishlist', 'be': 'Адкрыць Wishlist'},
}


def tx(name, lang=None, **kw):
    """Текст на языке lang ('ua' / 'en' / 'be'); если язык неизвестен — обе версии подряд.
    Подписи кнопок (btn_*) в этом случае склеиваются через « / ». {поля} подставляются из kw."""
    d = TEXTS[name]
    if lang in d:
        out = d[lang]
    elif name == 'stop_label' or name.startswith('btn_'):
        out = f"{d['ua']} / {d['en']}"
    elif name == 'reply_header':
        out = '💬 Підтримка / Support:\n\n'
    else:
        out = f"{d['ua']}\n{d['en']}"
    return out.format(**kw) if kw else out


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


def is_cancel_command(text):
    return command_of(text) == '/cancel'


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
        return False
    if row.get('blocked') or not row.get('active'):
        return False  # обычная болтовня с ботом или заблокированный — игнорируем

    lang = get_chat_lang(user_id)
    text = message.get('text')
    if not text:
        send_text(chat_id, tx('only_text', lang))
        return True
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
    return True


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


# ============================================================
# СТВОРЕННЯ ЗАПИСУ З ПОСИЛАННЯ: людина надсилає (або пересилає) боту посилання ->
# бот пропонує створити запис і крок за кроком питає: назва, ціна, кількість, група, фото.
# Стан розмови лежить у таблиці bot_drafts (на Vercel між запитами нічого не зберігається).
# ============================================================
APP_URL = (os.environ.get('APP_URL') or 'https://wishlistsite.vercel.app').rstrip('/')
ITEMS_TABLE = 'wishlist_items'
DRAFT_TABLE = 'bot_drafts'
DRAFT_TTL_MIN = 60                 # скільки чекаємо відповіді, потім чернетка «згасає»
PHOTO_BUCKET = 'wishlist-photos'   # той самий, що в api/upload.js
MAX_IMAGE_BYTES = 5 * 1024 * 1024
TITLE_MAX = 50
GROUP_MAX = 50
GROUP_BUTTONS = 8
DRAFT_STEPS = ['title', 'price', 'qty', 'group', 'photo']

URL_RE = re.compile(r'https?://[^\s<>"\']+', re.I)


def find_url(message):
    """Перше http(s)-посилання в повідомленні (текст, підпис до фото, прихована url-сутність) або None."""
    for text_key, ent_key in (('text', 'entities'), ('caption', 'caption_entities')):
        text = message.get(text_key) or ''
        for ent in message.get(ent_key) or []:
            if ent.get('type') == 'text_link' and re.match(r'https?://', ent.get('url') or '', re.I):
                return ent['url']
        m = URL_RE.search(text)
        if m:
            return m.group(0).rstrip('.,;:!?)]}»…')
    return None


def is_only_url(message):
    text = (message.get('text') or '').strip()
    return bool(text) and URL_RE.fullmatch(text) is not None


def parse_price(text):
    """'1299', '1 299,50', '49.90' -> число; иначе None."""
    s = re.sub(r'[\s\u00a0]', '', text or '').replace(',', '.')
    if not re.fullmatch(r'\d{1,9}(\.\d{1,2})?', s):
        return None
    return float(s)


def parse_qty(text):
    s = (text or '').strip()
    m = re.fullmatch(r'(\d{1,3})\s*(шт\.?|pcs|pc|x|х)?', s, re.I)
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 999 else None


def fmt_num(n):
    n = float(n)
    return str(int(n)) if n == int(n) else f'{n:.2f}'


# ----- сховище чернеток -----
def draft_get(user_id):
    """{'step', 'data'} або None (немає / згасла / база недоступна)."""
    if not sb_enabled() or not user_id:
        return None
    try:
        resp = requests.get(
            f'{SUPABASE_URL}/rest/v1/{DRAFT_TABLE}',
            params={'user_id': f'eq.{user_id}', 'select': '*'},
            headers=_sb_headers(),
        )
        rows = resp.json() if resp.ok else []
        if not rows:
            return None
        row = rows[0]
        try:
            updated = datetime.fromisoformat((row.get('updated_at') or '').replace('Z', '+00:00'))
            if datetime.now(timezone.utc) - updated > timedelta(minutes=DRAFT_TTL_MIN):
                draft_clear(user_id)
                return None
        except ValueError:
            pass
        return {'step': row.get('step'), 'data': row.get('data') or {}}
    except Exception as e:
        print('draft_get failed:', e)
        return None


def draft_set(user_id, step, data):
    resp = requests.post(
        f'{SUPABASE_URL}/rest/v1/{DRAFT_TABLE}',
        params={'on_conflict': 'user_id'},
        headers=_sb_headers({'Prefer': 'resolution=merge-duplicates', 'Content-Type': 'application/json'}),
        json={'user_id': str(user_id), 'step': step, 'data': data,
              'updated_at': datetime.now(timezone.utc).isoformat()},
    )
    if not resp.ok:
        raise RuntimeError(f'draft_set failed: {resp.text}')


def draft_clear(user_id):
    if not sb_enabled() or not user_id:
        return
    try:
        requests.delete(
            f'{SUPABASE_URL}/rest/v1/{DRAFT_TABLE}',
            params={'user_id': f'eq.{user_id}'},
            headers=_sb_headers(),
        )
    except Exception as e:
        print('draft_clear failed:', e)


def clear_markup(chat_id, message_id):
    """Прибирає кнопки зі старого повідомлення бота (щоб не тиснули застарілі)."""
    if not message_id:
        return
    try:
        requests.post(f'{API_URL}/editMessageReplyMarkup', json={
            'chat_id': chat_id, 'message_id': message_id, 'reply_markup': {'inline_keyboard': []}})
    except Exception as e:
        print('clear_markup failed:', e)


def _btn(text, data):
    return {'text': text, 'callback_data': data}


def fetch_link_info(url):
    """Назва / ціна / картинка зі сторінки через наш /api/price. Будь-яка помилка -> порожній словник."""
    try:
        resp = requests.get(f'{APP_URL}/api/price', params={'url': url}, timeout=12)
        info = resp.json() if resp.ok else {}
        return info if isinstance(info, dict) else {}
    except Exception as e:
        print('fetch_link_info failed:', e)
        return {}


def user_items(user_id):
    resp = requests.get(
        f'{SUPABASE_URL}/rest/v1/{ITEMS_TABLE}',
        params={'user_id': f'eq.{user_id}', 'select': 'group_name,sort_order'},
        headers=_sb_headers(),
    )
    if not resp.ok:
        raise RuntimeError(f'items lookup failed: {resp.text}')
    return resp.json()


def group_names(rows):
    seen = []
    for r in rows:
        g = (r.get('group_name') or '').strip()
        if g and g not in seen:
            seen.append(g)
    return seen


def sort_order_for_new(rows, group):
    """Те саме правило, що в застосунку: нова запис — нагору списку, у наявну групу — на місце групи."""
    orders = [int(r.get('sort_order') or 0) for r in rows]
    if group:
        members = [int(r.get('sort_order') or 0) for r in rows if (r.get('group_name') or '').strip() == group]
        if members:
            return min(members)
    return (min(orders) - 1) if orders else 0


# ----- кроки розмови -----
def offer_link(chat_id, user_id, url):
    lang = get_chat_lang(user_id)
    shown = url if len(url) <= 300 else url[:300] + '…'
    keyboard = {'inline_keyboard': [[_btn(tx('btn_yes', lang), 'draft:yes'), _btn(tx('btn_no', lang), 'draft:no')]]}
    resp = send_text(chat_id, tx('draft_offer', lang, url=shown), reply_markup=keyboard)
    mid = None
    try:
        mid = (resp.json().get('result') or {}).get('message_id')
    except Exception:
        pass
    draft_set(user_id, 'offer', {'url': url, 'mid': mid})


def prompt_step(chat_id, user_id, step, data, lang):
    """Надсилає запитання поточного кроку, запам'ятовує id повідомлення (щоб прибрати кнопки пізніше)."""
    rows = [[]]
    cancel = _btn(tx('btn_cancel', lang), 'draft:cancel')
    if step == 'title':
        if data.get('s_title'):
            text = tx('draft_ask_title_sug', lang, title=data['s_title'])
            rows = [[_btn(tx('btn_use_title', lang), 'draft:title')]]
        else:
            text = tx('draft_ask_title', lang)
    elif step == 'price':
        if data.get('s_price'):
            text = tx('draft_ask_price_sug', lang, price=fmt_num(data['s_price']))
            rows = [[_btn(tx('btn_use_price', lang, price=fmt_num(data['s_price'])), 'draft:price')]]
        else:
            text = tx('draft_ask_price', lang)
        rows[0].append(_btn(tx('btn_skip', lang), 'draft:skip'))
    elif step == 'qty':
        text = tx('draft_ask_qty', lang)
        rows = [[_btn(tx('btn_skip', lang) + ' (1)', 'draft:skip')]]
    elif step == 'group':
        text = tx('draft_ask_group', lang)
        rows = [[_btn(g, f'draft:g:{i}')] for i, g in enumerate(data.get('groups') or [])]
        rows.append([_btn(tx('btn_no_group', lang), 'draft:skip')])
    else:  # photo
        text = tx('draft_ask_photo', lang)
        rows = [[]]
        if data.get('s_image'):
            rows[0].append(_btn(tx('btn_photo_link', lang), 'draft:photolink'))
        rows[0].append(_btn(tx('btn_no_photo', lang), 'draft:skip'))
    rows = [r for r in rows if r]
    rows.append([cancel])
    resp = send_text(chat_id, text, reply_markup={'inline_keyboard': rows})
    try:
        data['mid'] = (resp.json().get('result') or {}).get('message_id')
    except Exception:
        data['mid'] = None
    draft_set(user_id, step, data)


def go_to_step(chat_id, user_id, step, data, lang):
    if step == 'group':
        try:
            data['groups'] = group_names(user_items(user_id))[:GROUP_BUTTONS]
        except Exception as e:
            print('group lookup failed:', e)
            data['groups'] = []
    prompt_step(chat_id, user_id, step, data, lang)


def next_step(step):
    i = DRAFT_STEPS.index(step)
    return DRAFT_STEPS[i + 1] if i + 1 < len(DRAFT_STEPS) else None


def advance(chat_id, user_id, step, data, lang):
    """Записує, що поточний крок пройдено, і переходить до наступного (або зберігає запис)."""
    nxt = next_step(step)
    if nxt is None:
        finish_draft(chat_id, user_id, data, lang)
    else:
        go_to_step(chat_id, user_id, nxt, data, lang)


def download_telegram_photo(file_id):
    info = requests.post(f'{API_URL}/getFile', json={'file_id': file_id})
    if not info.ok:
        raise RuntimeError(f'getFile failed: {info.text}')
    path = (info.json().get('result') or {}).get('file_path')
    if not path:
        raise RuntimeError('no file_path')
    resp = requests.get(f'https://api.telegram.org/file/bot{BOT_TOKEN}/{path}', timeout=20)
    if not resp.ok:
        raise RuntimeError('photo download failed')
    return resp.content, 'image/jpeg'


def download_image_url(url):
    resp = requests.get(url, timeout=15, headers={'User-Agent': 'Mozilla/5.0 (compatible; WishlistBot)'})
    if not resp.ok:
        raise RuntimeError('image download failed')
    ctype = (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower()
    if not ctype.startswith('image/') or 'svg' in ctype:
        raise RuntimeError(f'not a usable image: {ctype}')
    if len(resp.content) > MAX_IMAGE_BYTES:
        raise RuntimeError('image too large')
    return resp.content, ctype


def upload_photo(user_id, item_id, content, ctype):
    ext = {'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif'}.get(ctype, 'jpg')
    path = f'{user_id}/{item_id}.{ext}'
    resp = requests.post(
        f'{SUPABASE_URL}/storage/v1/object/{PHOTO_BUCKET}/{path}',
        headers=_sb_headers({'Content-Type': ctype, 'x-upsert': 'true'}),
        data=content,
    )
    if not resp.ok:
        raise RuntimeError(f'upload failed: {resp.text}')
    return f'{SUPABASE_URL}/storage/v1/object/public/{PHOTO_BUCKET}/{path}'


def finish_draft(chat_id, user_id, data, lang):
    """Створює запис у wishlist_items (так само, як це робить застосунок) і прощається."""
    try:
        rows = user_items(user_id)
        group = data.get('group') or None
        price = float(data.get('price') or 0)
        is_auto = bool(data.get('price_auto'))
        resp = requests.post(
            f'{SUPABASE_URL}/rest/v1/{ITEMS_TABLE}',
            headers=_sb_headers({'Content-Type': 'application/json', 'Prefer': 'return=representation'}),
            json={
                'user_id': str(user_id),
                'title': data['title'],
                'price': price,
                'quantity': int(data.get('qty') or 1),
                'link': data.get('url') or '',
                'photo_url': None,
                'group_name': group,
                'sort_order': sort_order_for_new(rows, group),
                'price_auto': is_auto,
                'price_checked_at': datetime.now(timezone.utc).isoformat() if is_auto else None,
            },
        )
        if not resp.ok:
            raise RuntimeError(f'insert failed: {resp.text}')
        created = resp.json()
        item_id = created[0]['id'] if isinstance(created, list) and created else None
    except Exception as e:
        print('finish_draft failed:', e)
        draft_clear(user_id)
        send_text(chat_id, tx('error', lang))
        return

    text = tx('draft_done', lang, title=data['title'])
    photo = data.get('photo')
    if photo and item_id is not None:
        try:
            content, ctype = download_telegram_photo(photo['tg']) if 'tg' in photo else download_image_url(photo['url'])
            url = upload_photo(user_id, item_id, content, ctype)
            patch = requests.patch(
                f'{SUPABASE_URL}/rest/v1/{ITEMS_TABLE}',
                params={'id': f'eq.{item_id}'},
                headers=_sb_headers({'Content-Type': 'application/json'}),
                json={'photo_url': url},
            )
            if not patch.ok:
                raise RuntimeError(f'photo_url update failed: {patch.text}')
        except Exception as e:
            print('draft photo failed:', e)
            text += '\n' + tx('draft_done_photo_fail', lang)
    draft_clear(user_id)
    send_text(chat_id, text, reply_markup={'inline_keyboard': [[
        {'text': tx('btn_open_app', lang), 'web_app': {'url': APP_URL}}]]})


def cancel_draft(chat_id, user_id, draft=None, notify=True):
    draft = draft if draft is not None else draft_get(user_id)
    if not draft:
        return False
    clear_markup(chat_id, (draft['data'] or {}).get('mid'))
    draft_clear(user_id)
    if notify:
        send_text(chat_id, tx('draft_cancelled', get_chat_lang(user_id)))
    return True


def handle_draft_message(message, draft, lang):
    """Відповідь людини (текст або фото) на поточне запитання. True — повідомлення використано."""
    chat_id = message['chat']['id']
    user_id = (message.get('from') or {}).get('id') or chat_id
    step, data = draft['step'], draft['data']
    text = (message.get('text') or '').strip()
    if step == 'offer':
        return False  # чекаємо кнопку; звичайний текст — не відповідь
    if step == 'photo':
        photos = message.get('photo')
        if not photos:
            send_text(chat_id, tx('draft_not_photo', lang))
            return True
        data['photo'] = {'tg': photos[-1]['file_id']}
    elif not text:
        return False
    elif step == 'title':
        if len(text) > TITLE_MAX:
            send_text(chat_id, tx('draft_title_long', lang, n=len(text)))
            return True
        data['title'] = text
    elif step == 'price':
        value = parse_price(text)
        if value is None:
            send_text(chat_id, tx('draft_bad_number', lang))
            return True
        data['price'] = value
        data['price_auto'] = False
    elif step == 'qty':
        n = parse_qty(text)
        if n is None:
            send_text(chat_id, tx('draft_bad_qty', lang))
            return True
        data['qty'] = n
    elif step == 'group':
        if len(text) > GROUP_MAX:
            send_text(chat_id, tx('draft_group_long', lang))
            return True
        data['group'] = text
    clear_markup(chat_id, data.get('mid'))
    advance(chat_id, user_id, step, data, lang)
    return True


def handle_draft_callback(callback):
    message = callback.get('message') or {}
    chat_id = (message.get('chat') or {}).get('id')
    user_id = (callback.get('from') or {}).get('id') or chat_id
    action = (callback.get('data') or '').split(':', 1)[1] if ':' in (callback.get('data') or '') else ''
    draft = draft_get(user_id)
    lang = get_chat_lang(user_id)
    # застаріла кнопка (чернетки вже немає або це не останнє повідомлення бота)
    if not draft or (draft['data'] or {}).get('mid') != message.get('message_id'):
        clear_markup(chat_id, message.get('message_id'))
        return
    step, data = draft['step'], draft['data']

    if action == 'cancel':
        cancel_draft(chat_id, user_id, draft)
        return
    clear_markup(chat_id, message.get('message_id'))

    if step == 'offer':
        if action == 'no':
            draft_clear(user_id)
            send_text(chat_id, tx('draft_declined', lang))
        elif action == 'yes':
            info = fetch_link_info(data['url'])
            new = {'url': data['url']}
            title = (info.get('title') or '').strip()
            if title:
                new['s_title'] = title if len(title) <= TITLE_MAX else title[:TITLE_MAX - 1].rstrip() + '…'
            try:
                if info.get('price') and float(info['price']) > 0:
                    new['s_price'] = float(info['price'])
            except (TypeError, ValueError):
                pass
            if info.get('image'):
                new['s_image'] = info['image']
            go_to_step(chat_id, user_id, 'title', new, lang)
        return

    if step == 'title' and action == 'title' and data.get('s_title'):
        data['title'] = data['s_title']
    elif step == 'price' and action == 'price' and data.get('s_price'):
        data['price'], data['price_auto'] = data['s_price'], True
    elif step == 'price' and action == 'skip':
        data['price'], data['price_auto'] = 0, False
    elif step == 'qty' and action == 'skip':
        data['qty'] = 1
    elif step == 'group' and action == 'skip':
        data['group'] = None
    elif step == 'group' and action.startswith('g:') and action[2:].isdigit():
        idx = int(action[2:])
        groups = data.get('groups') or []
        if idx >= len(groups):
            return
        data['group'] = groups[idx]
    elif step == 'photo' and action == 'photolink' and data.get('s_image'):
        data['photo'] = {'url': data['s_image']}
    elif step == 'photo' and action == 'skip':
        data['photo'] = None
    else:
        return
    advance(chat_id, user_id, step, data, lang)


def handle_private_message(message, uid):
    """Звичайне (не команда) повідомлення в особистому чаті:
    1) відповідь на крок створення запису; 2) звернення до підтримки; 3) посилання -> пропозиція створити запис."""
    chat_id = message['chat']['id']
    draft = draft_get(uid)
    lang = get_chat_lang(uid) if (draft or find_url(message)) else None
    if draft:
        if is_only_url(message):
            clear_markup(chat_id, (draft['data'] or {}).get('mid'))   # нове посилання замість старої чернетки
        elif handle_draft_message(message, draft, lang):
            return
    if forward_to_support(message):  # спрацює лише якщо людина в режимі звернення (/message)
        return
    url = find_url(message)
    if url and sb_enabled():
        try:
            offer_link(chat_id, uid, url)
        except Exception as e:
            print('offer_link failed:', e)
            send_text(chat_id, tx('error', lang))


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
        elif is_cancel_command(text):
            if chat.get('type', 'private') == 'private':
                cancel_draft(chat['id'], uid)
        elif is_message_command(text):
            if chat.get('type', 'private') == 'private':
                cancel_draft(chat['id'], uid, notify=False)
                start_support(message)
        elif is_reset_command(text):
            user_id = (message.get('from') or {}).get('id') or message['chat']['id']
            lang = get_chat_lang(user_id)
            ok = reset_user_settings(user_id)
            if chat.get('type', 'private') == 'private':
                cancel_draft(chat['id'], user_id, notify=False)
            send_text(message['chat']['id'], tx('reset_ok' if ok else 'reset_fail', lang))
            if ok and chat.get('type', 'private') == 'private':
                set_chat_lang(user_id, None)
                send_chat_language_prompt(chat['id'])  # язык чата тоже сброшен — спрашиваем заново
        elif not text.startswith('/') and chat.get('type', 'private') == 'private':
            handle_private_message(message, uid)
        return

    callback = update.get('callback_query')
    if callback:
        data = callback.get('data', '')
        if (callback.get('message') or {}).get('chat', {}).get('type', 'private') == 'private':
            register_user((callback.get('from') or {}).get('id'))
        if data.startswith('support:'):
            handle_support_callback(callback)
        elif data.startswith('draft:'):
            handle_draft_callback(callback)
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
