import json
import os
import re
import threading
import time
import telebot
from telebot.types import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup

# Вставь токен сюда для локального теста (при запуске на хостинге можно также задать TOKEN_BOT)
TOKEN = os.environ.get("TOKEN_BOT") or "ТВОЙ_ТОКЕН_ЗДЕСЬ"
TARGET_GROUP = "@chat_mafia_lol"
GROUP_INVITE_URL = "https://t.me/chat_mafia_lol"
MAX_AGE = 122
RULES_URL = "https://telegra.ph/PRAVILA-CHATA-02-22-35"

OWNER_ID = 6291495014
OWNER_USERNAME = "officersquare"

DEFAULT_ADMIN_ID = 7798379121
DEFAULT_ADMIN_USERNAME = "figatip"

if not TOKEN or TOKEN == "ТВОЙ_ТОКЕН_ЗДЕСЬ":
    raise ValueError("Вставь токен бота в переменную TOKEN!")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(BASE_DIR, "users_db.json")
MUTES_FILE = os.path.join(BASE_DIR, "active_mutes.json")
BANS_FILE = os.path.join(BASE_DIR, "bans_db.json")
WARNS_FILE = os.path.join(BASE_DIR, "warns_db.json")
PROFILES_FILE = os.path.join(BASE_DIR, "profiles_db.json")
RANKS_FILE = os.path.join(BASE_DIR, "ranks_db.json")
CMD_RANKS_FILE = os.path.join(BASE_DIR, "cmd_ranks.json")
AUTO_REPLIES_FILE = os.path.join(BASE_DIR, "auto_replies.json")
RANK2_MUTES_FILE = os.path.join(BASE_DIR, "rank2_mutes.json")

DEFAULT_CMD_RANKS = {
    "правила": 1,
    "пол": 1,
    "возраст": 1,
    "кто я": 1,
    "список участников": 1,
    "ранги": 1,
    "муты": 2,
    "баны": 2,
    "варны": 2,
    "мут": 2,
    "автоответ": 2,
    "снять автоответ": 2,
    "команда ранг": 2,
    "бан": 3,
    "кик": 3,
    "размут": 3,
    "разбан": 3,
    "сняварн": 3,
    "повысить": 3,
    "снять ранг": 3,
}

RANK_NAMES = {
    1: "Участник",
    2: "Миниадмин",
    3: "Админ",
    4: "Владелец",
}

bot = telebot.TeleBot(TOKEN)
group_started = False
state_lock = threading.Lock()
stop_event = threading.Event()


def load_json(filename, default):
    if not os.path.exists(filename):
        return default
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(filename, data):
    try:
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка сохранения {filename}: {e}")


users_db = load_json(USERS_FILE, {})
active_mutes = load_json(MUTES_FILE, [])
bans_db = load_json(BANS_FILE, {})
warns_db = load_json(WARNS_FILE, {})
profiles_db = load_json(PROFILES_FILE, {})
ranks_db = load_json(RANKS_FILE, {})
cmd_ranks_db = load_json(CMD_RANKS_FILE, dict(DEFAULT_CMD_RANKS))
auto_replies_db = load_json(AUTO_REPLIES_FILE, [])
rank2_mutes_db = load_json(RANK2_MUTES_FILE, {})

for _k, _v in DEFAULT_CMD_RANKS.items():
    if _k not in cmd_ranks_db:
        cmd_ranks_db[_k] = _v


def clean_name_text(text):
    if not text:
        return ""
    cleaned = re.sub(r"[^0-9A-Za-zА-Яа-яЁёІіЇїЄєҐґ\s]", " ", text)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def remember_user(user):
    if not user or getattr(user, "is_bot", False):
        return
    uid = str(user.id)
    raw_name = user.first_name or ""
    cleaned_name = clean_name_text(raw_name)
    raw_username = user.username or ""
    username_lower = raw_username.lower()

    with state_lock:
        users_db[uid] = {
            "id": user.id,
            "username": raw_username,
            "first_name": raw_name,
            "clean_name": cleaned_name,
            "username_lower": username_lower,
        }
        save_json(USERS_FILE, users_db)


def log_message(message):
    try:
        if message.from_user:
            remember_user(message.from_user)
        if message.reply_to_message and message.reply_to_message.from_user:
            remember_user(message.reply_to_message.from_user)
        print(
            f"[MSG] chat={message.chat.id} (@{message.chat.username}) "
            f"from={message.from_user.id if message.from_user else '?'} "
            f"name={repr(message.from_user.first_name if message.from_user else '')} "
            f"text={repr(message.text)}"
        )
    except Exception as e:
        print(f"Ошибка логирования: {e}")


def format_user_mention(user_id, username="", first_name=""):
    if username:
        return f"@{username.lstrip('@')}"
    if first_name:
        return f"{first_name} (ID: {user_id})"
    return f"ID: {user_id}"


def is_owner_identity(user_id, username=""):
    uid = int(user_id)
    uname = (username or "").lstrip("@").lower()
    if uid == OWNER_ID or (uname and uname == OWNER_USERNAME):
        return True
    return False


def get_user_rank(user_id, username=""):
    uid = int(user_id)
    uname = (username or "").lstrip("@").lower()
    if is_owner_identity(uid, uname):
        return 4
    if uid == DEFAULT_ADMIN_ID or (uname and uname == DEFAULT_ADMIN_USERNAME):
        with state_lock:
            entry = ranks_db.get(str(uid))
            if isinstance(entry, dict) and isinstance(entry.get("rank"), int):
                return max(3, min(4, entry["rank"]))
        return 3

    with state_lock:
        entry = ranks_db.get(str(uid))
        if isinstance(entry, dict) and isinstance(entry.get("rank"), int):
            return max(1, min(4, entry["rank"]))
        if isinstance(entry, int):
            return max(1, min(4, entry))
    return 1


def get_rank_grant_meta(user_id):
    with state_lock:
        entry = ranks_db.get(str(user_id))
        if isinstance(entry, dict):
            return entry.get("set_by"), entry.get("rank")
    return None, None


def set_user_rank(target_id, new_rank, set_by_id):
    uid_str = str(target_id)
    with state_lock:
        if new_rank <= 1:
            ranks_db.pop(uid_str, None)
        else:
            ranks_db[uid_str] = {
                "rank": int(new_rank),
                "set_by": int(set_by_id) if set_by_id is not None else None,
            }
        save_json(RANKS_FILE, ranks_db)


def get_cmd_required_rank(cmd_key):
    with state_lock:
        return int(cmd_ranks_db.get(cmd_key, DEFAULT_CMD_RANKS.get(cmd_key, 1)))


def check_cmd_permission(message, cmd_key):
    if not message.from_user:
        return False
    req_rank = get_cmd_required_rank(cmd_key)
    user_rank = get_user_rank(message.from_user.id, message.from_user.username)
    if user_rank < req_rank:
        bot.reply_to(
            message,
            f"❌ Недостаточно прав для команды «{cmd_key}». "
            f"Нужен ранг: {req_rank} ({RANK_NAMES.get(req_rank, '')}), "
            f"ваш ранг: {user_rank} ({RANK_NAMES.get(user_rank, '')}).",
        )
        return False
    return True


def is_target_group(message):
    if message.chat.type not in ["group", "supergroup"]:
        return False
    if message.chat.username:
        return f"@{message.chat.username.lower()}" == TARGET_GROUP.lower()
    return False


TIME_UNIT_REGEX = re.compile(
    r"(?<!\d)(\d+)\s*(секунд[ауы]?|сек\.?|мину[ттыау]?|минут[ауы]?|мин\.?|час[аоов]?|ч\.?|год[аоов]?|лет)(?![А-Яа-яЁёA-Za-z0-9_])",
    flags=re.IGNORECASE | re.UNICODE,
)


def parse_duration_and_rest(text_line):
    match = TIME_UNIT_REGEX.search(text_line)
    if not match:
        return None, None, text_line

    amount = int(match.group(1))
    unit_raw = match.group(2).lower()

    if unit_raw.startswith("сек"):
        seconds = amount
        unit_label = (
            "секунд"
            if amount % 10 == 0 or 5 <= amount % 10 <= 9 or 11 <= amount % 100 <= 14
            else ("секунда" if amount % 10 == 1 else "секунды")
        )
    elif unit_raw.startswith("мин"):
        seconds = amount * 60
        unit_label = (
            "минут"
            if amount % 10 == 0 or 5 <= amount % 10 <= 9 or 11 <= amount % 100 <= 14
            else ("минута" if amount % 10 == 1 else "минуты")
        )
    elif unit_raw.startswith("час") or unit_raw in ["ч", "ч."]:
        seconds = amount * 3600
        unit_label = (
            "часов"
            if amount % 10 == 0 or 5 <= amount % 10 <= 9 or 11 <= amount % 100 <= 14
            else ("час" if amount % 10 == 1 else "часа")
        )
    else:
        if amount > MAX_AGE:
            amount = MAX_AGE
        seconds = amount * 365 * 24 * 3600
        unit_label = (
            "лет"
            if amount % 10 == 0 or 5 <= amount % 10 <= 9 or 11 <= amount % 100 <= 14
            else ("год" if amount % 10 == 1 else "года")
        )

    duration_text = f"{amount} {unit_label}"
    cleaned_line = (
        text_line[: match.start()] + " " + text_line[match.end() :]
    ).strip()
    cleaned_line = re.sub(r"\s+", " ", cleaned_line)
    return seconds, duration_text, cleaned_line


def resolve_target_user(message, arg_line_without_time):
    if message.reply_to_message and message.reply_to_message.from_user:
        u = message.reply_to_message.from_user
        return u.id, u.username or "", u.first_name or ""

    u_match = re.search(r"@([A-Za-z0-9_]{3,})", arg_line_without_time)
    if u_match:
        uname_lower = u_match.group(1).lower()
        with state_lock:
            for info in users_db.values():
                if info.get("username_lower") == uname_lower:
                    return (
                        info["id"],
                        info.get("username", ""),
                        info.get("first_name", ""),
                    )
        try:
            chat_obj = bot.get_chat(f"@{u_match.group(1)}")
            remember_user(chat_obj)
            return chat_obj.id, chat_obj.username or "", chat_obj.first_name or ""
        except Exception:
            return None, None, None

    id_match = re.search(r"\b(\d{5,15})\b", arg_line_without_time)
    if id_match:
        uid = int(id_match.group(1))
        with state_lock:
            info = users_db.get(str(uid))
        if info:
            return info["id"], info.get("username", ""), info.get("first_name", "")
        try:
            chat_obj = bot.get_chat(uid)
            return chat_obj.id, chat_obj.username or "", chat_obj.first_name or ""
        except Exception:
            return uid, "", ""

    return None, None, None


def build_punishment_message(
    action_past, target_mention, duration_text, admin_mention, reason
):
    time_part = f"на {duration_text}" if duration_text else "навсегда"
    reason_text = reason.strip() if reason and reason.strip() else "не указана"
    return (
        f"{target_mention} был {action_past} {time_part},\n"
        f"администратор: {admin_mention}\n"
        f'Причина: "{reason_text}"'
    )


def unmute_user_action(chat_id, user_id):
    bot.restrict_chat_member(
        chat_id,
        user_id,
        permissions=ChatPermissions(
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_polls=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
        ),
    )


def mute_watcher_loop():
    while not stop_event.is_set():
        now = int(time.time())
        to_notify = []
        with state_lock:
            remaining = []
            for item in active_mutes:
                if now >= item["unmute_at"]:
                    to_notify.append(item)
                else:
                    remaining.append(item)
            if len(remaining) != len(active_mutes):
                active_mutes[:] = remaining
                save_json(MUTES_FILE, active_mutes)

        for item in to_notify:
            if stop_event.is_set():
                return
            try:
                unmute_user_action(item["chat_id"], item["user_id"])
            except Exception:
                pass
            try:
                bot.send_message(
                    item["chat_id"],
                    f"🔊 Пользователь {item['user_label']} размучен (срок мута истёк).",
                )
            except Exception:
                pass

        stop_event.wait(2)


def apply_timed_mute(chat_id, target_id, target_mention, seconds, duration_text):
    tg_until = int(time.time()) + min(max(seconds, 30), 366 * 24 * 3600)
    bot.restrict_chat_member(
        chat_id,
        target_id,
        until_date=tg_until,
        permissions=ChatPermissions(can_send_messages=False),
    )
    unmute_at = int(time.time()) + seconds
    with state_lock:
        active_mutes[:] = [
            x
            for x in active_mutes
            if not (x["chat_id"] == chat_id and x["user_id"] == target_id)
        ]
        active_mutes.append({
            "chat_id": chat_id,
            "user_id": target_id,
            "user_label": target_mention,
            "unmute_at": unmute_at,
            "duration_text": duration_text,
        })
        save_json(MUTES_FILE, active_mutes)


def consume_rank2_mute_quota(user_id):
    uid_str = str(user_id)
    today_key = time.strftime("%Y-%m-%d", time.localtime())
    with state_lock:
        user_rec = rank2_mutes_db.get(uid_str, {"day": today_key, "count": 0})
        if user_rec.get("day") != today_key:
            user_rec = {"day": today_key, "count": 0}
        if user_rec.get("count", 0) >= 2:
            return False, 0
        user_rec["count"] = user_rec.get("count", 0) + 1
        rank2_mutes_db[uid_str] = user_rec
        save_json(RANK2_MUTES_FILE, rank2_mutes_db)
        return True, 2 - user_rec["count"]


STRICT_FIELD_PATTERN = re.compile(
    r"^(?:/?)(пол|возраст)(?:\s+(.*))?$",
    flags=re.IGNORECASE | re.DOTALL,
)
ALLOWED_GENDERS = {"мужчина", "девушка", "гермафродит", "интерсекс"}
GENDER_REJECT_TEXT = (
    "извините, но мы принимаем только"
    " мужчина/девушка/гермафродит/интерсекс"
)
AGE_REJECT_TEXT = (
    "нельзя поставить такое сообщение. Только цифра, число/подросток"
)


def validate_field_value(field_word, raw_value):
    field = field_word.lower()
    val = (raw_value or "").strip()

    if field == "пол":
        if val.lower() in ALLOWED_GENDERS:
            return True, val.lower(), None
        return False, None, GENDER_REJECT_TEXT

    if field == "возраст":
        if not val:
            return False, None, AGE_REJECT_TEXT
        if re.fullmatch(r"\d+", val):
            if int(val) <= MAX_AGE:
                return True, val, None
            return False, None, AGE_REJECT_TEXT
        if val.lower() == "подросток":
            return True, "подросток", None
        return False, None, AGE_REJECT_TEXT

    return False, None, AGE_REJECT_TEXT


def extract_quoted_blocks(text):
    quoted = re.findall(r'"([^"]+)"|“([^”]+)”|«([^»]+)»', text)
    result = []
    for q in quoted:
        val = next((part for part in q if part), "").strip()
        if val:
            result.append(val)
    return result
    def is_cmd_start(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?(?:start|старт)(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE
        )
    )


def is_cmd_rules(m):
    return bool(m.text) and bool(
        re.match(r"^/?правила(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_commands(m):
    return bool(m.text) and bool(
        re.match(r"^/?команды(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_who_am_i(m):
    return bool(m.text) and bool(
        re.match(r"^/?кто\s+я$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_members_list(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?(?:список\s+участников|списокучастников)(?:@\w+)?$",
            m.text.strip(),
            flags=re.IGNORECASE,
        )
    )


def is_cmd_ranks_info(m):
    return bool(m.text) and bool(
        re.match(r"^/?ранги(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_mutes_list(m):
    return bool(m.text) and bool(
        re.match(r"^/?муты(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_bans_list(m):
    return bool(m.text) and bool(
        re.match(r"^/?баны(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_remove_auto_reply(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?снять\s*автоответ(?:\s|$)",
            m.text.strip(),
            flags=re.IGNORECASE,
        )
    )


def is_cmd_auto_reply(m):
    return bool(m.text) and bool(
        re.match(r"^/?автоответ(?:\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_set_cmd_rank(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?команда\s+ранг(?:\s|$)", m.text.strip(), flags=re.IGNORECASE
        )
    )


def is_cmd_promote(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?(?:повысить|повышение\s+ранга)(?:\s|$)",
            m.text.strip(),
            flags=re.IGNORECASE,
        )
    )


def is_cmd_remove_rank(m):
    return bool(m.text) and bool(
        re.match(r"^/?снять\s+ранг(?:\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_warns(m):
    return bool(m.text) and bool(
        re.match(r"^/?варны(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_unwarn(m):
    return bool(m.text) and bool(
        re.match(
            r"^/?(?:сняварн|снять\s+варн)(?:\b|@|\s|$)",
            m.text.strip(),
            flags=re.IGNORECASE,
        )
    )


def is_cmd_warn(m):
    return bool(m.text) and bool(
        re.match(r"^/?варн(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_mute(m):
    return bool(m.text) and bool(
        re.match(r"^/?мут(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_unmute(m):
    return bool(m.text) and bool(
        re.match(r"^/?размут(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_ban(m):
    return bool(m.text) and bool(
        re.match(r"^/?бан(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_unban(m):
    return bool(m.text) and bool(
        re.match(r"^/?разбан(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_kick(m):
    return bool(m.text) and bool(
        re.match(r"^/?кик(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
    )


def is_cmd_strict_field(m):
    return bool(m.text) and bool(STRICT_FIELD_PATTERN.match(m.text.strip()))


@bot.message_handler(content_types=["text"], func=is_cmd_start)
def handle_start(message):
    global group_started
    log_message(message)

    if message.chat.type == "private":
        keyboard = InlineKeyboardMarkup()
        keyboard.add(
            InlineKeyboardButton("ВОЙТИ В ГРУППУ", url=GROUP_INVITE_URL)
        )
        bot.send_message(
            message.chat.id,
            "Здравствуйте! Я официальный бот администратор группы"
            " 🕴️Mafia/Crocodile🐊! Я предназначен для одной группы, все штуки и"
            " т.д. главной группы уже настроены, а изменить их нельзя.",
            reply_markup=keyboard,
        )
    elif message.chat.type in ["group", "supergroup"]:
        if is_target_group(message):
            if not group_started:
                bot.reply_to(
                    message,
                    f"Здравствуйте! Так как я бот именно группы {TARGET_GROUP} тут уже"
                    " всё настроено.",
                )
                group_started = True
            else:
                bot.reply_to(
                    message, f"Я уже настроен, так как я создан для группы {TARGET_GROUP}"
                )
        else:
            bot.reply_to(
                message, f"Я работаю только в официальной группе {TARGET_GROUP}!"
            )


@bot.message_handler(content_types=["text"], func=is_cmd_rules)
def handle_rules(message):
    log_message(message)
    if not check_cmd_permission(message, "правила"):
        return

    bot.reply_to(message, f"правила чата: {RULES_URL}")


@bot.message_handler(content_types=["text"], func=is_cmd_commands)
def handle_commands(message):
    log_message(message)

    text = (
        "📋 Список команд (регистр и / не обязательны):\n"
        "━━━━━━━━━━━━━━\n"
        "👤 ПРОФИЛЬ И ИНФО\n"
        "• правила — ссылка на правила чата\n"
        "• команды — список команд бота\n"
        "• пол [мужчина/девушка/гермафродит/интерсекс] — задать пол\n"
        "• возраст [0-122 / подросток] — задать возраст\n"
        "• кто я — узнать свой ID, ранг, варны, пол и возраст\n"
        "• список участников — показать сохранённый список участников и их ID\n"
        "• ранги — посмотреть систему рангов (1–4)\n"
        "━━━━━━━━━━━━━━\n"
        "🛡 МОДЕРАЦИЯ\n"
        "• мут [время] [@username / ID / ответ] (на 2-й строке — причина)\n"
        "• размут [@username / ID / ответ] — снять мут\n"
        "• муты — кто сейчас в муте\n"
        "• бан [время] [@username / ID / ответ] (на 2-й строке — причина)\n"
        "• разбан [@username / ID / ответ] — разбан\n"
        "• баны — список забаненных\n"
        "• кик [@username / ID / ответ] — кикнуть из чата\n"
        "• варн [@username / ID / ответ] (на 2-й строке — причина; 3 варна = мут на 1 час)\n"
        "• сняварн / снять варн [@username / ID / ответ] — снять 1 варн\n"
        "• варны [@username / ID / ответ] — посмотреть варны\n"
        "━━━━━━━━━━━━━━\n"
        "⚙️ РАНГИ И АВТООТВЕТ\n"
        '• автоответ "слово/фраза" "ответ" — добавить автоответ (строго в кавычках)\n'
        '• снять автоответ "слово/фраза" — удалить автоответ\n'
        "• команда ранг [команда] [1-4] — задать минимальный ранг команды\n"
        "• повысить [@username / ID] [2-4] — выдать/изменить ранг (для 4 ранга нужно: подтвердить)\n"
        "• снять ранг [@username / ID] — снять ранг\n"
        "━━━━━━━━━━━━━━"
    )
    bot.reply_to(message, text)


@bot.message_handler(content_types=["text"], func=is_cmd_ranks_info)
def handle_ranks_info(message):
    log_message(message)
    if not check_cmd_permission(message, "ранги"):
        return

    text = (
        "🎖 Система рангов:\n"
        "1: Участник — правила, пол, возраст, кто я, список участников\n"
        "2: Миниадмин — муты, баны, варны, мут (макс. 5 мин, до 2 раз в день), автоответ, снять автоответ, команда ранг\n"
        "3: Админ — мут, бан, кик, варн (своего ранга и ниже), размут, разбан, сняварн, повысить (до 3 ранга)\n"
        "4: Владелец — всё, варн админам, повышение до 4 ранга с контролем"
    )
    bot.reply_to(message, text)


@bot.message_handler(content_types=["text"], func=is_cmd_who_am_i)
def handle_who_am_i(message):
    log_message(message)
    if not check_cmd_permission(message, "кто я"):
        return
    u = message.from_user
    if not u:
        return

    uid_str = str(u.id)
    with state_lock:
        user_warns = list(warns_db.get(uid_str, []))
        prof = dict(profiles_db.get(uid_str, {}))

    rank_num = get_user_rank(u.id, u.username)
    rank_label = f"{rank_num} ({RANK_NAMES.get(rank_num, 'Участник')})"
    uname_text = f"@{u.username}" if u.username else "не указан"
    gender_text = prof.get("пол") or "не указан"
    age_text = prof.get("возраст") or "не указан"

    bot.reply_to(
        message,
        f"🪪 Информация о тебе:\n"
        f"Имя: {u.first_name or 'без имени'}\n"
        f"Username: {uname_text}\n"
        f"ID: {u.id}\n"
        f"Ранг: {rank_label}\n"
        f"Пол: {gender_text}\n"
        f"Возраст: {age_text}\n"
        f"Варнов: {len(user_warns)}/3",
    )


@bot.message_handler(content_types=["text"], func=is_cmd_members_list)
def handle_members_list(message):
    log_message(message)
    if not check_cmd_permission(message, "список участников"):
        return
    with state_lock:
        current_users = list(users_db.values())

    if not current_users:
        return bot.reply_to(
            message,
            "👥 Список участников пока пуст (бот добавляет сюда тех, кто пишет в"
            " чат после его запуска).",
        )

    lines = [f"👥 Список участников ({len(current_users)}):"]
    for idx, info in enumerate(current_users[:30], start=1):
        uid = info.get("id")
        fname = info.get("first_name") or "без имени"
        uname = info.get("username") or ""
        u_str = f"@{uname}" if uname else "без ника"
        r_num = get_user_rank(uid, uname)
        lines.append(f"{idx}. {fname} ({u_str}) — ID: {uid} [ранг {r_num}]")

    if len(current_users) > 30:
        lines.append(f"...и ещё {len(current_users) - 30} участников.")

    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(content_types=["text"], func=is_cmd_mutes_list)
def handle_mutes_list(message):
    log_message(message)
    if not check_cmd_permission(message, "муты"):
        return

    now = int(time.time())
    with state_lock:
        items = [
            x
            for x in active_mutes
            if x.get("chat_id") == message.chat.id and x.get("unmute_at", 0) > now
        ]

    if not items:
        return bot.reply_to(message, "🔇 Активных временных мутов в базе нет.")

    lines = [f"🔇 Временные муты ({len(items)}):"]
    for idx, item in enumerate(items, start=1):
        rem = max(1, item["unmute_at"] - now)
        lines.append(
            f"{idx}. {item.get('user_label')} — осталось ~{rem} сек. ({item.get('duration_text', 'на время')})"
        )
    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(content_types=["text"], func=is_cmd_bans_list)
def handle_bans_list(message):
    log_message(message)
    if not check_cmd_permission(message, "баны"):
        return

    chat_key = str(message.chat.id)
    with state_lock:
        chat_bans = dict(bans_db.get(chat_key, {}))

    if not chat_bans:
        return bot.reply_to(message, "⛔ Записанных банов пока нет.")

    lines = [f"⛔ Забаненные ({len(chat_bans)}):"]
    for idx, (uid_str, b_info) in enumerate(list(chat_bans.items())[:30], start=1):
        label = b_info.get("label") or f"ID: {uid_str}"
        dur = b_info.get("duration") or "навсегда"
        lines.append(f"{idx}. {label} — {dur}")
    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(content_types=["text"], func=is_cmd_remove_auto_reply)
def handle_auto_reply_remove(message):
    log_message(message)
    if not check_cmd_permission(message, "снять автоответ"):
        return

    body = re.sub(
        r"^/?снять\s*автоответ(?:@\w+)?",
        "",
        message.text.strip(),
        flags=re.IGNORECASE,
    ).strip()

    quoted = extract_quoted_blocks(body)
    target_raw = quoted[0] if quoted else body.strip().strip('"“«»')
    target_norm = clean_name_text(target_raw)

    if not target_norm:
        with state_lock:
            items = list(auto_replies_db)
        if not items:
            return bot.reply_to(message, "ℹ️ Список автоответов пуст.")
        lines = [
            '⚠️ Укажи фразу/слово в кавычках, например: снять автоответ "привет как дела"\n\nАктивные автоответы:'
        ]
        for i, item in enumerate(items, start=1):
            lines.append(f'{i}. "{item.get("trigger")}" → "{item.get("reply")}"')
        return bot.reply_to(message, "\n".join(lines))

    with state_lock:
        before_len = len(auto_replies_db)
        auto_replies_db[:] = [
            item
            for item in auto_replies_db
            if item.get("trigger_norm") != target_norm
        ]
        removed = len(auto_replies_db) < before_len
        if removed:
            save_json(AUTO_REPLIES_FILE, auto_replies_db)

    if removed:
        bot.reply_to(message, f'🗑 Автоответ на "{target_raw}" удалён.')
    else:
        bot.reply_to(message, f'⚠️ Автоответ на "{target_raw}" не найден.')


@bot.message_handler(content_types=["text"], func=is_cmd_auto_reply)
def handle_auto_reply_add(message):
    log_message(message)
    if not check_cmd_permission(message, "автоответ"):
        return

    body = re.sub(
        r"^/?автоответ(?:@\w+)?", "", message.text.strip(), flags=re.IGNORECASE
    ).strip()
    pairs = extract_quoted_blocks(body)

    if len(pairs) < 2:
        return bot.reply_to(
            message,
            '⚠️ Используй кавычки для фразы и ответа:\n'
            'автоответ "привет как дела" "хорошо, а у тебя"',
        )

    trigger_raw, reply_raw = pairs[0], pairs[1]
    trigger_norm = clean_name_text(trigger_raw)
    if not trigger_norm or not reply_raw:
        return bot.reply_to(
            message,
            '⚠️ Фраза и ответ не должны быть пустыми.\n'
            'Пример: автоответ "привет как дела" "хорошо, а у тебя"',
        )

    with state_lock:
        updated = False
        for item in auto_replies_db:
            if item.get("trigger_norm") == trigger_norm:
                item["trigger"] = trigger_raw
                item["reply"] = reply_raw
                updated = True
                break
        if not updated:
            auto_replies_db.append({
                "trigger": trigger_raw,
                "trigger_norm": trigger_norm,
                "reply": reply_raw,
            })
        save_json(AUTO_REPLIES_FILE, auto_replies_db)

    action_word = "обновлён" if updated else "добавлен"
    bot.reply_to(
        message,
        f'✅ Автоответ {action_word} (точное совпадение): "{trigger_raw}" → "{reply_raw}"',
    )


@bot.message_handler(content_types=["text"], func=is_cmd_set_cmd_rank)
def handle_set_cmd_rank(message):
    log_message(message)
    if not check_cmd_permission(message, "команда ранг"):
        return

    actor_rank = get_user_rank(message.from_user.id, message.from_user.username)
    body = re.sub(
        r"^/?команда\s+ранг(?:@\w+)?",
        "",
        message.text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    m = re.match(r"^(.+?)\s+([1-4])$", body)
    if not m:
        return bot.reply_to(
            message,
            "⚠️ Формат: команда ранг [название команды] [1-4]\n"
            "Пример: команда ранг мут 3",
        )

    cmd_name = clean_name_text(m.group(1))
    new_req_rank = int(m.group(2))

    if cmd_name not in DEFAULT_CMD_RANKS:
        known = ", ".join(sorted(DEFAULT_CMD_RANKS.keys()))
        return bot.reply_to(
            message, f"⚠️ Неизвестная команда «{cmd_name}». Доступные: {known}"
        )

    if new_req_rank > actor_rank:
        return bot.reply_to(
            message,
            f"❌ Нельзя поставить для команды ранг {new_req_rank}, так как ваш ранг — {actor_rank}.",
        )

    with state_lock:
        cmd_ranks_db[cmd_name] = new_req_rank
        save_json(CMD_RANKS_FILE, cmd_ranks_db)

    bot.reply_to(
        message,
        f"✅ Для команды «{cmd_name}» установлен минимальный ранг: {new_req_rank} ({RANK_NAMES.get(new_req_rank, '')}).",
    )


@bot.message_handler(content_types=["text"], func=is_cmd_promote)
def handle_promote(message):
    log_message(message)
    if not check_cmd_permission(message, "повысить"):
        return

    actor_id = message.from_user.id
    actor_rank = get_user_rank(actor_id, message.from_user.username)

    body = re.sub(
        r"^/?(?:повысить|повышение\s+ранга)(?:@\w+)?",
        "",
        message.text.splitlines()[0].strip(),
        flags=re.IGNORECASE,
    ).strip()

    confirmed = bool(re.search(r"\bподтвердить\b", body, flags=re.IGNORECASE))
    body_clean = re.sub(
        r"\bподтвердить\b", "", body, flags=re.IGNORECASE
    ).strip()

    rank_match = re.search(r"(?:^|\s)([1-4])(?=$|\s)", body_clean)
    if not rank_match:
        return bot.reply_to(
            message,
            "⚠️ Формат: повысить [@username / ID / ответ] [2-4]\n"
            "Для 4 ранга добавь в конце слово: подтвердить",
        )

    new_rank = int(rank_match.group(1))
    arg_part = (
        body_clean[: rank_match.start()] + " " + body_clean[rank_match.end() :]
    ).strip()

    target_id, target_uname, target_fname = resolve_target_user(message, arg_part)
    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Укажи @username, ID или ответь на сообщение пользователя.",
        )

    if new_rank > actor_rank:
        return bot.reply_to(
            message,
            f"❌ Нельзя выдать ранг {new_rank}, ваш максимум — {actor_rank} ({RANK_NAMES.get(actor_rank, '')}).",
        )

    if new_rank == 4 and not confirmed:
        return bot.reply_to(
            message,
            "🛡 Контроль выдачи 4 ранга (Владелец): для подтверждения отправь команду с «подтвердить» в конце.",
        )

    target_current_rank = get_user_rank(target_id, target_uname)
    set_by_id, _ = get_rank_grant_meta(target_id)

    if target_current_rank > actor_rank and actor_rank < 4:
        return bot.reply_to(
            message,
            "❌ Нельзя изменять ранг участника с рангом выше вашего.",
        )

    if target_current_rank >= 3 and actor_rank == 3 and set_by_id != actor_id:
        return bot.reply_to(
            message,
            "❌ Этот 3 ранг выдал не вы — изменить или снять его может только тот, кто поставил (или владелец).",
        )

    set_user_rank(target_id, new_rank, actor_id)
    mention = format_user_mention(target_id, target_uname, target_fname)
    bot.reply_to(
        message,
        f"✅ Ранг пользователя {mention} установлен на {new_rank} ({RANK_NAMES.get(new_rank, '')}).",
    )


@bot.message_handler(content_types=["text"], func=is_cmd_remove_rank)
def handle_remove_rank(message):
    log_message(message)
    if not check_cmd_permission(message, "снять ранг"):
        return

    actor_id = message.from_user.id
    actor_rank = get_user_rank(actor_id, message.from_user.username)

    body = re.sub(
        r"^/?снять\s+ранг(?:@\w+)?",
        "",
        message.text.splitlines()[0].strip(),
        flags=re.IGNORECASE,
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(message, body)
    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Укажи @username, ID или ответь на сообщение пользователя.",
        )

    target_current_rank = get_user_rank(target_id, target_uname)
    if target_current_rank <= 1:
        return bot.reply_to(message, "ℹ️ У пользователя уже 1 ранг (Участник).")

    set_by_id, _ = get_rank_grant_meta(target_id)

    if actor_rank < 4:
        if target_current_rank >= 3 and set_by_id != actor_id:
            return bot.reply_to(
                message,
                "❌ Вы не можете снять этот ранг, так как его выдал другой администратор или владелец.",
            )
        if target_current_rank == 2 and set_by_id not in (None, actor_id, OWNER_ID):
            return bot.reply_to(
                message,
                "❌ Вы не можете снять этот 2 ранг.",
            )

    set_user_rank(target_id, 1, actor_id)
    mention = format_user_mention(target_id, target_uname, target_fname)
    bot.reply_to(
        message,
        f"✅ Ранг снят: {mention} теперь 1 ({RANK_NAMES[1]}).",
    )
    @bot.message_handler(content_types=["text"], func=is_cmd_warns)
def handle_warns_list(message):
    log_message(message)
    if not check_cmd_permission(message, "варны"):
        return
    if message.chat.type == "private":
        return

    first_line = re.sub(
        r"^/?варны(?:@\w+)?",
        "",
        message.text.splitlines()[0].strip(),
        flags=re.IGNORECASE,
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )
    if not target_id:
        target_id = message.from_user.id
        target_uname = message.from_user.username or ""
        target_fname = message.from_user.first_name or ""

    mention = format_user_mention(target_id, target_uname, target_fname)
    with state_lock:
        items = list(warns_db.get(str(target_id), []))

    if not items:
        return bot.reply_to(message, f"📌 У {mention} нет варнов (0/3).")

    lines = [f"⚠️ Варны {mention} ({len(items)}/3):"]
    for idx, w in enumerate(items, start=1):
        lines.append(f"{idx}. Причина: \"{w.get('reason', 'не указана')}\"")
    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(content_types=["text"], func=is_cmd_unwarn)
def handle_unwarn(message):
    log_message(message)
    if not check_cmd_permission(message, "сняварн"):
        return
    if message.chat.type == "private":
        return

    first_line = re.sub(
        r"^/?(?:сняварн|снять\s+варн)(?:@\w+)?",
        "",
        message.text.splitlines()[0].strip(),
        flags=re.IGNORECASE,
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )
    if not target_id:
        return bot.reply_to(
            message, "⚠️ Укажите @username, ID или ответьте на сообщение пользователя."
        )

    mention = format_user_mention(target_id, target_uname, target_fname)
    uid_str = str(target_id)

    with state_lock:
        items = warns_db.get(uid_str, [])
        if not items:
            return bot.reply_to(message, f"ℹ️ У {mention} и так нет варнов.")
        items.pop()
        if items:
            warns_db[uid_str] = items
        else:
            warns_db.pop(uid_str, None)
        save_json(WARNS_FILE, warns_db)
        left_count = len(items)

    bot.reply_to(
        message, f"✅ Снят 1 варн у {mention}. Осталось варнов: {left_count}/3."
    )


@bot.message_handler(content_types=["text"], func=is_cmd_warn)
def handle_warn(message):
    log_message(message)
    if not check_cmd_permission(message, "варн"):
        return
    if message.chat.type == "private":
        return

    lines = message.text.splitlines()
    first_line = re.sub(
        r"^/?варн(?:@\w+)?", "", lines[0].strip(), flags=re.IGNORECASE
    ).strip()
    reason = "\n".join(lines[1:]).strip() if len(lines) > 1 else "не указана"

    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )
    if not target_id:
        return bot.reply_to(
            message, "⚠️ Укажите @username, ID или ответьте на сообщение пользователя."
        )

    actor_rank = get_user_rank(message.from_user.id, message.from_user.username)
    target_rank = get_user_rank(target_id, target_uname)

    if actor_rank < 4 and target_rank > actor_rank:
        return bot.reply_to(
            message,
            "❌ Нельзя выдать варн участнику с рангом выше вашего.",
        )
    if target_rank > actor_rank:
        return bot.reply_to(message, "❌ Нельзя выдать варн участнику выше вашего ранга.")

    mention = format_user_mention(target_id, target_uname, target_fname)
    admin_mention = format_user_mention(
        message.from_user.id, message.from_user.username, message.from_user.first_name
    )
    uid_str = str(target_id)

    with state_lock:
        items = warns_db.get(uid_str, [])
        items.append(
            {"reason": reason, "by": message.from_user.id, "ts": int(time.time())}
        )
        warns_db[uid_str] = items
        save_json(WARNS_FILE, warns_db)
        count = len(items)

    reply_text = (
        f"⚠️ {mention} получил варн ({count}/3),\n"
        f"администратор: {admin_mention}\n"
        f'Причина: "{reason}"'
    )

    if count >= 3:
        try:
            apply_timed_mute(message.chat.id, target_id, mention, 3600, "1 час")
            with state_lock:
                warns_db.pop(uid_str, None)
                save_json(WARNS_FILE, warns_db)
            reply_text += (
                "\n🔇 Набрано 3/3 варнов — выдан авто-мут на 1 час, варны обнулены."
            )
        except Exception as e:
            reply_text += f"\n⚠️ Авто-мут не сработал: {e}"

    bot.reply_to(message, reply_text)


@bot.message_handler(content_types=["text"], func=is_cmd_mute)
def handle_mute(message):
    log_message(message)
    if not check_cmd_permission(message, "мут"):
        return
    if message.chat.type == "private":
        return

    lines = message.text.splitlines()
    first_line = re.sub(
        r"^/?мут(?:@\w+)?", "", lines[0].strip(), flags=re.IGNORECASE
    ).strip()
    reason = "\n".join(lines[1:]).strip() if len(lines) > 1 else ""

    seconds, duration_text, line_without_time = parse_duration_and_rest(
        first_line
    )
    target_id, target_uname, target_fname = resolve_target_user(
        message, line_without_time
    )

    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Не удалось определить пользователя. Укажите @username, ID или"
            " ответьте на сообщение.",
        )

    actor_rank = get_user_rank(message.from_user.id, message.from_user.username)
    target_rank = get_user_rank(target_id, target_uname)

    if target_rank >= 3 and actor_rank < 4:
        return bot.reply_to(message, "❌ Нельзя замутить администратора.")

    if actor_rank == 2:
        if seconds is None or seconds > 300:
            return bot.reply_to(
                message,
                "❌ Для 2 ранга (Миниадмин) мут разрешён максимум на 5 минут.",
            )
        allowed, rem_today = consume_rank2_mute_quota(message.from_user.id)
        if not allowed:
            return bot.reply_to(
                message,
                "❌ Лимит мутов для 2 ранга исчерпан (максимум 2 раза в день).",
            )

    target_mention = format_user_mention(target_id, target_uname, target_fname)
    admin_mention = format_user_mention(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    try:
        if seconds is not None:
            apply_timed_mute(
                message.chat.id, target_id, target_mention, seconds, duration_text
            )
        else:
            bot.restrict_chat_member(
                message.chat.id,
                target_id,
                until_date=0,
                permissions=ChatPermissions(can_send_messages=False),
            )

        msg = build_punishment_message(
            "замучен", target_mention, duration_text, admin_mention, reason
        )
        if actor_rank == 2:
            msg += f"\n(Осталось мутов на сегодня для 2 ранга: {rem_today}/2)"
        bot.reply_to(message, msg)
    except Exception as e:
        bot.reply_to(message, f"❌ Ошибка при выдаче мута: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_unmute)
def handle_unmute(message):
    log_message(message)
    if not check_cmd_permission(message, "размут"):
        return
    if message.chat.type == "private":
        return

    lines = message.text.splitlines()
    first_line = re.sub(
        r"^/?размут(?:@\w+)?", "", lines[0].strip(), flags=re.IGNORECASE
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )

    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Укажите @username, ID или ответьте на сообщение пользователя.",
        )

    target_mention = format_user_mention(target_id, target_uname, target_fname)

    try:
        unmute_user_action(message.chat.id, target_id)
        with state_lock:
            active_mutes[:] = [
                x
                for x in active_mutes
                if not (x["chat_id"] == message.chat.id and x["user_id"] == target_id)
            ]
            save_json(MUTES_FILE, active_mutes)

        bot.reply_to(message, f"🔊 Пользователь {target_mention} размучен.")
    except Exception as e:
        bot.reply_to(message, f"❌ Ошибка при снятии мута: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_ban)
def handle_ban(message):
    log_message(message)
    if not check_cmd_permission(message, "бан"):
        return
    if message.chat.type == "private":
        return

    lines = message.text.splitlines()
    first_line = re.sub(
        r"^/?бан(?:@\w+)?", "", lines[0].strip(), flags=re.IGNORECASE
    ).strip()
    reason = "\n".join(lines[1:]).strip() if len(lines) > 1 else ""

    seconds, duration_text, line_without_time = parse_duration_and_rest(
        first_line
    )
    target_id, target_uname, target_fname = resolve_target_user(
        message, line_without_time
    )

    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Не удалось определить пользователя. Укажите @username, ID или"
            " ответьте на сообщение.",
        )

    actor_rank = get_user_rank(message.from_user.id, message.from_user.username)
    target_rank = get_user_rank(target_id, target_uname)
    if target_rank >= 3 and actor_rank < 4:
        return bot.reply_to(message, "❌ Нельзя забанить администратора.")

    target_mention = format_user_mention(target_id, target_uname, target_fname)
    admin_mention = format_user_mention(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )

    try:
        if seconds is not None:
            tg_until = int(time.time()) + min(max(seconds, 30), 366 * 24 * 3600)
            bot.ban_chat_member(message.chat.id, target_id, until_date=tg_until)
        else:
            bot.ban_chat_member(message.chat.id, target_id)

        with state_lock:
            chat_key = str(message.chat.id)
            chat_bans = dict(bans_db.get(chat_key, {}))
            chat_bans[str(target_id)] = {
                "label": target_mention,
                "duration": duration_text or "навсегда",
                "reason": reason or "не указана",
            }
            bans_db[chat_key] = chat_bans
            save_json(BANS_FILE, bans_db)

        msg = build_punishment_message(
            "забанен", target_mention, duration_text, admin_mention, reason
        )
        bot.reply_to(message, msg)
    except Exception as e:
        bot.reply_to(message, f"❌ Ошибка при бане: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_unban)
def handle_unban(message):
    log_message(message)
    if not check_cmd_permission(message, "разбан"):
        return
    if message.chat.type == "private":
        return

    lines = message.text.splitlines()
    first_line = re.sub(
        r"^/?разбан(?:@\w+)?", "", lines[0].strip(), flags=re.IGNORECASE
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )

    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Укажите @username, ID или ответьте на сообщение пользователя.",
        )

    target_mention = format_user_mention(target_id, target_uname, target_fname)

    try:
        bot.unban_chat_member(message.chat.id, target_id, only_if_banned=True)
        with state_lock:
            chat_key = str(message.chat.id)
            chat_bans = dict(bans_db.get(chat_key, {}))
            chat_bans.pop(str(target_id), None)
            bans_db[chat_key] = chat_bans
            save_json(BANS_FILE, bans_db)

        bot.reply_to(message, f"✅ Пользователь {target_mention} разбанен.")
    except Exception as e:
        bot.reply_to(message, f"❌ Не удалось разбанить: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_kick)
def handle_kick(message):
    log_message(message)
    if not check_cmd_permission(message, "кик"):
        return
    if message.chat.type == "private":
        return

    first_line = re.sub(
        r"^/?кик(?:@\w+)?",
        "",
        message.text.splitlines()[0].strip(),
        flags=re.IGNORECASE,
    ).strip()
    target_id, target_uname, target_fname = resolve_target_user(
        message, first_line
    )
    if not target_id:
        return bot.reply_to(
            message,
            "⚠️ Укажите @username, ID или ответьте на сообщение пользователя.",
        )

    actor_rank = get_user_rank(message.from_user.id, message.from_user.username)
    target_rank = get_user_rank(target_id, target_uname)
    if target_rank >= 3 and actor_rank < 4:
        return bot.reply_to(message, "❌ Нельзя кикнуть администратора.")

    target_mention = format_user_mention(target_id, target_uname, target_fname)
    try:
        bot.ban_chat_member(message.chat.id, target_id)
        bot.unban_chat_member(message.chat.id, target_id, only_if_banned=True)
        bot.reply_to(message, f"👢 Пользователь {target_mention} кикнут из чата.")
    except Exception as e:
        bot.reply_to(message, f"❌ Не удалось кикнуть: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_strict_field)
def handle_strict_field(message):
    log_message(message)
    match = STRICT_FIELD_PATTERN.match(message.text.strip())
    if not match:
        return

    field_word = match.group(1).lower()
    if not check_cmd_permission(message, field_word):
        return

    raw_value = match.group(2) or ""
    is_ok, cleaned_val, err_text = validate_field_value(field_word, raw_value)
    if not is_ok:
        bot.reply_to(message, err_text)
        return

    uid_str = str(message.from_user.id) if message.from_user else None
    if uid_str:
        with state_lock:
            prof = dict(profiles_db.get(uid_str, {}))
            prof[field_word] = cleaned_val
            profiles_db[uid_str] = prof
            save_json(PROFILES_FILE, profiles_db)

    bot.reply_to(message, f"✅ Значение для «{field_word}» принято: {cleaned_val}")


@bot.message_handler(content_types=["text", "photo", "sticker", "voice"])
def handle_other_messages(message):
    log_message(message)
    if not message.text:
        return
    msg_norm = clean_name_text(message.text)
    if not msg_norm:
        return

    with state_lock:
        replies_snapshot = list(auto_replies_db)

    for item in replies_snapshot:
        trig = item.get("trigger_norm", "")
        rep = item.get("reply", "")
        if trig and rep and msg_norm == trig:
            try:
                bot.reply_to(message, rep)
            except Exception as e:
                print(f"Ошибка автоответа: {e}")
            break


threading.Thread(target=mute_watcher_loop, daemon=True).start()
print("Бот Mafia/Crocodile запущен!")

try:
    while not stop_event.is_set():
        try:
            bot.infinity_polling(
                skip_pending=True, timeout=30, long_polling_timeout=30
            )
        except KeyboardInterrupt:
            break
        except Exception as e:
            if stop_event.is_set():
                break
            print(f"[POLLING ERROR] {e}. Перезапуск через 5 секунд...")
            stop_event.wait(5)
finally:
    stop_event.set()
    try:
        bot.stop_polling()
    except Exception:
        pass
    print("Бот остановлен.")
    
