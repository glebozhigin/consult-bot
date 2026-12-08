"""Интерфейс агента «Консульт»: Telegram-бот или консоль.

Запуск (из папки проекта):
    python3 src/bot.py            — Telegram (нужен BOT_TOKEN в .env)
    python3 src/bot.py --console  — чат в терминале, без Telegram
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import journal
from agent import Agent

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

HELP = ("Я бот кафедры: помогаю записаться на консультацию к преподавателю.\n\n"
        "Спросите, например:\n"
        "• Когда консультации у Орехова?\n"
        "• Как отменить запись?\n"
        "• Запишите меня к Лунёвой в среду\n"
        "• Статус заявки 0001\n\n"
        "/report — сводка по обращениям")


def load_env():
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


agent = None
cases = {}   # chat_id -> анонимный номер обращения для журнала (без персональных данных)


def reply_to(chat_id, text):
    """Обрабатывает одно сообщение и возвращает текст ответа. Журнал пишется здесь."""
    if text.strip() in ("/start", "/help"):
        return HELP
    if text.strip() == "/report":
        return journal.report()

    case_id = cases.setdefault(chat_id, uuid.uuid4().hex[:8])
    journal.write_event("—", "—", case_id, "сообщение получено")
    category, action, answer = agent.handle(chat_id, text)
    if agent.ai_failed:   # F9: событие о недоступности нейросети
        journal.write_event(category, "нейросеть недоступна", case_id, "запасной ответ")
    journal.write_event(category, action, case_id, "ответ отправлен")
    return answer


# ---------------- Telegram ----------------

def tg_call(token, method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(params).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as resp:
        return json.load(resp)["result"]


def run_telegram():
    token = os.environ.get("BOT_TOKEN", "")
    if not token or "сюда" in token.lower():
        sys.exit("Нет токена. Добавь в .env строку BOT_TOKEN=... (см. README).")
    print(f"Бот @{tg_call(token, 'getMe')['username']} запущен. Остановить: Control+C")
    offset = 0
    while True:
        try:
            updates = tg_call(token, "getUpdates", offset=offset, timeout=30)
        except (urllib.error.URLError, TimeoutError) as err:
            print("Нет связи с Telegram, повтор через 5 секунд:", err)
            time.sleep(5)
            continue
        for upd in updates:
            offset = upd["update_id"] + 1
            msg = upd.get("message", {})
            if "text" not in msg:
                continue
            chat_id = msg["chat"]["id"]
            try:
                tg_call(token, "sendChatAction", chat_id=chat_id, action="typing")
                answer = reply_to(chat_id, msg["text"])
            except Exception as err:     # одна ошибка не должна ронять бота
                print("Ошибка:", err)
                answer = "Что-то пошло не так. Попробуйте ещё раз чуть позже."
            tg_call(token, "sendMessage", chat_id=chat_id, text=answer[:4000])


# ---------------- Консоль ----------------

def run_console():
    print(HELP + "\n\n(выход — /quit)")
    while True:
        try:
            text = input("\n🧑 ")
        except EOFError:
            break
        if text.strip() == "/quit":
            break
        print("🤖 " + reply_to("console", text))


if __name__ == "__main__":
    load_env()
    agent = Agent()
    run_console() if "--console" in sys.argv else run_telegram()
