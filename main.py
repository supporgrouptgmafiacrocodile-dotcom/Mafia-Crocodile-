import json
import os
import re
import threading
import time
import telebot
from telebot.types import ChatPermissions

TOKEN = "ТВОЙ_ТОКЕН_ЗДЕСЬ"
TARGET_GROUP = "@chat_mafia_lol"
MAX_AGE = 122

if not TOKEN or TOKEN == "ТВОЙ_ТОКЕН_ЗДЕСЬ":
  raise ValueError("Вставь токен бота в переменную TOKEN!")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(BASE_DIR, "users_db.json")
MUTES_FILE = os.path.join(BASE_DIR, "active_mutes.json")
WARNS_FILE = os.path.join(BASE_DIR, "warns_db.json")
PROFILES_FILE = os.path.join(BASE_DIR, "profiles_db.json")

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
warns_db = load_json(WARNS_FILE, {})
profiles_db = load_json(PROFILES_FILE, {})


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


def format_user_profile(uid, info):
  uid_str = str(uid)
  fname = info.get("first_name") or "без имени"
  uname = info.get("username") or ""
  u_str = f"@{uname}" if uname else "не указан"

  with state_lock:
    prof = dict(profiles_db.get(uid_str, {}))
    warns_count = len(warns_db.get(uid_str, []))

  gender_str = prof.get("пол") or "не указан"
  age_str = prof.get("возраст") or "не указан"

  return (
      f"🪪 Профиль:\n"
      f"Имя: {fname}\n"
      f"Ник (@username): {u_str}\n"
      f"ID: {uid}\n"
      f"Пол: {gender_str}\n"
      f"Возраст: {age_str}\n"
      f"Варнов: {warns_count}/3"
  )


def get_member_status(chat_id, user_id):
  try:
    member = bot.get_chat_member(chat_id, user_id)
    return member.status
  except Exception as e:
    print(f"Ошибка проверки статуса участника: {e}")
    return None


def is_admin(chat_id, user_id):
  return get_member_status(chat_id, user_id) in ["administrator", "creator"]


def is_owner(chat_id, user_id):
  return get_member_status(chat_id, user_id) == "creator"


def is_target_group(message):
  if message.chat.type not in ["group", "supergroup"]:
    return False
  if message.chat.username:
    return f"@{message.chat.username.lower()}" == TARGET_GROUP.lower()
  return False


TIME_UNIT_REGEX = re.compile(
    r"\b(\d+)\s*(секунд[ауы]?|сек\.?|мину[ттыы]?|мин\.?|час[аоов]?|ч\.?|год[аоов]?|лет)\b",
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
    for info in users_db.values():
      if info.get("username_lower") == uname_lower:
        return info["id"], info.get("username", ""), info.get("first_name", "")
    try:
      chat_obj = bot.get_chat(f"@{u_match.group(1)}")
      remember_user(chat_obj)
      return chat_obj.id, chat_obj.username or "", chat_obj.first_name or ""
    except Exception:
      return None, None, None

  id_match = re.search(r"\b(\d{5,15})\b", arg_line_without_time)
  if id_match:
    uid = int(id_match.group(1))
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


def is_cmd_start(m):
  return bool(m.text) and bool(
      re.match(
          r"^/?(?:start|старт)(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE
      )
  )


def is_cmd_commands(m):
  return bool(m.text) and bool(
      re.match(r"^/?команды(?:@\w+)?$", m.text.strip(), flags=re.IGNORECASE)
  )


def is_cmd_who_am_i(m):
  return bool(m.text) and bool(
      re.match(r"^/?кто\s+я$", m.text.strip(), flags=re.IGNORECASE)
  )


def is_cmd_warns(m):
  return bool(m.text) and bool(
      re.match(r"^/?варны(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
  )


def is_cmd_unwarn(m):
  return bool(m.text) and bool(
      re.match(r"^/?сняварн(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
  )


def is_cmd_warn(m):
  return bool(m.text) and bool(
      re.match(r"^/?варн(?:\b|@|\s|$)", m.text.strip(), flags=re.IGNORECASE)
  )


def is_cmd_members_list(m):
  return bool(m.text) and bool(
      re.match(
          r"^/?(?:список\s+участников|списокучастников)(?:@\w+)?$",
          m.text.strip(),
          flags=re.IGNORECASE,
      )
  )


def is_cmd_find_id(m):
  return bool(m.text) and bool(
      re.match(
          r"^/?поискайди(?:@\w+)?(?:\s+.*)?$",
          m.text.strip(),
          flags=re.IGNORECASE | re.DOTALL,
      )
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


def is_cmd_strict_field(m):
  return bool(m.text) and bool(STRICT_FIELD_PATTERN.match(m.text.strip()))


@bot.message_handler(content_types=["text"], func=is_cmd_start)
def handle_start(message):
  global group_started
  log_message(message)

  if message.chat.type == "private":
    bot.send_message(
        message.chat.id,
        "Здравствуйте! Я официальный бот администратор группы"
        " 🕴️Mafia/Crocodile🐊! Я предназначен для одной группы, все штуки и"
        " т.д. главной группы уже настроены, а изменить их нельзя.",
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


@bot.message_handler(content_types=["text"], func=is_cmd_commands)
def handle_commands(message):
  log_message(message)
  text = (
      "📋 Список команд (регистр и / не обязательны):\n\n"
      "• пол [мужчина/девушка/гермафродит/интерсекс] — задать пол\n"
      "• возраст [0-122 / подросток] — задать возраст\n"
      "• кто я — узнать свой ID, статус, варны, пол и возраст\n"
      "• список участников — показать сохранённый список участников\n\n"
      "• мут [время] [@username / ID / ответ]\n"
      "  На второй строке можно указать причину.\n"
      "  Без времени — мут навсегда.\n\n"
      "• размут [@username / ID / ответ] — снять мут\n\n"
      "• бан [время] [@username / ID / ответ] — бан (без времени — навсегда)\n"
      "  На второй строке можно указать причину.\n\n"
      "• разбан [@username / ID / ответ] — разбан\n\n"
      "• варн [@username / ID / ответ] — выдать варн (3 варна = мут на 1 час)\n"
      "  На второй строке можно указать причину.\n\n"
      "• сняварн [@username / ID / ответ] — снять 1 варн\n"
      "• варны [@username / ID / ответ] — посмотреть варны\n"
      "• поискайди(БЕТА ТЕСТ!) имя/ник — найти профиль и ID по похожему нику/имени"
  )
  bot.reply_to(message, text)


@bot.message_handler(content_types=["text"], func=is_cmd_who_am_i)
def handle_who_am_i(message):
  log_message(message)
  u = message.from_user
  if not u:
    return

  uid_str = str(u.id)
  with state_lock:
    user_warns = list(warns_db.get(uid_str, []))
    prof = dict(profiles_db.get(uid_str, {}))

  role_text = (
      "Администратор"
      if (message.chat.type != "private" and is_admin(message.chat.id, u.id))
      else "Участник"
  )
  uname_text = f"@{u.username}" if u.username else "не указан"
  gender_text = prof.get("пол") or "не указан"
  age_text = prof.get("возраст") or "не указан"

  bot.reply_to(
      message,
      f"🪪 Информация о тебе:\n"
      f"Имя: {u.first_name or 'без имени'}\n"
      f"Username: {uname_text}\n"
      f"ID: {u.id}\n"
      f"Роль: {role_text}\n"
      f"Пол: {gender_text}\n"
      f"Возраст: {age_text}\n"
      f"Варнов: {len(user_warns)}/3",
  )


@bot.message_handler(content_types=["text"], func=is_cmd_members_list)
def handle_members_list(message):
  log_message(message)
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
    lines.append(f"{idx}. {fname} ({u_str}) — ID: {uid}")

  if len(current_users) > 30:
    lines.append(f"...и ещё {len(current_users) - 30} участников.")

  bot.reply_to(message, "\n".join(lines))
              @bot.message_handler(content_types=["text"], func=is_cmd_warns)
def handle_warns_list(message):
  log_message(message)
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
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

  first_line = re.sub(
      r"^/?сняварн(?:@\w+)?",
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
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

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
  if is_owner(message.chat.id, target_id):
    return bot.reply_to(message, "❌ Нельзя выдать варн владельцу чата.")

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


@bot.message_handler(content_types=["text"], func=is_cmd_find_id)
def handle_find_id(message):
  log_message(message)
  if message.chat.type == "private":
    return bot.reply_to(message, "Эта команда работает только в группе.")
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

  raw_args = re.sub(
      r"^/?поискайди(?:@\w+)?", "", message.text.strip(), flags=re.IGNORECASE
  ).strip()
  raw_args = raw_args.lstrip("@").strip("\"'«»“”")
  query_name = clean_name_text(raw_args)
  query_nick = raw_args.lower().strip()

  if not query_name and not query_nick:
    return bot.reply_to(
        message,
        "⚠️ Напиши ник или имя после команды. Пример: поискайди саша или"
        " поискайди @nick\n"
        f"В списке участников сейчас записей: {len(users_db)}",
    )

  with state_lock:
    current_users = list(users_db.values())

  matches = []
  for info in current_users:
    raw_first = info.get("first_name", "")
    cleaned_first = clean_name_text(raw_first)
    uname_lower = info.get("username_lower", "")

    name_match = bool(query_name and cleaned_first and query_name in cleaned_first)
    nick_match = bool(query_nick and uname_lower and query_nick in uname_lower)

    if name_match or nick_match:
      matches.append(info)

  if not matches:
    return bot.reply_to(
        message,
        f'🔍 В списке участников по запросу "{raw_args}" никого не нашёл.\n'
        f"Записей в списке: {len(current_users)} (бот запоминает тех, кто пишет"
        " в чат после его запуска).",
    )

  if len(matches) == 1:
    info = matches[0]
    return bot.reply_to(
        message,
        f"✅ Найден 1 пользователь в списке участников:\n"
        f"{format_user_profile(info['id'], info)}",
    )

  lines = [
      f'🔎 Найдено совпадений в списке участников по "{raw_args}": {len(matches)}'
  ]
  for idx, info in enumerate(matches[:10], start=1):
    uid = info.get("id")
    fname = info.get("first_name") or "без имени"
    uname = info.get("username") or ""
    u_str = f"@{uname}" if uname else "без ника"
    lines.append(f"{idx}. {fname} ({u_str}) — ID: {uid}")

  if len(matches) > 1:
    first_info = matches[0]
    lines.append("\nПервый найденный профиль:")
    lines.append(format_user_profile(first_info["id"], first_info))

  bot.reply_to(message, "\n".join(lines))


@bot.message_handler(content_types=["text"], func=is_cmd_mute)
def handle_mute(message):
  log_message(message)
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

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

  if is_admin(message.chat.id, target_id):
    return bot.reply_to(message, "❌ Нельзя замутить администратора.")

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
    bot.reply_to(message, msg)
  except Exception as e:
    bot.reply_to(message, f"❌ Ошибка при выдаче мута: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_unmute)
def handle_unmute(message):
  log_message(message)
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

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
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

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

  if is_admin(message.chat.id, target_id):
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

    msg = build_punishment_message(
        "забанен", target_mention, duration_text, admin_mention, reason
    )
    bot.reply_to(message, msg)
  except Exception as e:
    bot.reply_to(message, f"❌ Ошибка при бане: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_unban)
def handle_unban(message):
  log_message(message)
  if message.chat.type == "private":
    return
  if not is_admin(message.chat.id, message.from_user.id):
    return bot.reply_to(message, "❌ Эта команда только для администраторов.")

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
    bot.reply_to(message, f"✅ Пользователь {target_mention} разбанен.")
  except Exception as e:
    bot.reply_to(message, f"❌ Не удалось разбанить: {e}")


@bot.message_handler(content_types=["text"], func=is_cmd_strict_field)
def handle_strict_field(message):
  log_message(message)
  match = STRICT_FIELD_PATTERN.match(message.text.strip())
  if not match:
    return

  field_word = match.group(1).lower()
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
