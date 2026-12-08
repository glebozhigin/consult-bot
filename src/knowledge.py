"""Модуль базы знаний: загрузка записей «вопрос — ответ» и поиск подходящей записи."""

import json
from difflib import SequenceMatcher
from pathlib import Path

KB_PATH = Path(__file__).resolve().parent.parent / "data" / "knowledge_base.json"


def normalize(text):
    """Приводит текст к единому виду: нижний регистр, «ё» → «е», без лишних пробелов."""
    return " ".join(text.lower().replace("ё", "е").split())


def load_kb(path=KB_PATH):
    """Читает базу знаний из JSON-файла и возвращает список записей."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def score(message, entry):
    """Оценивает от 0 до 1, насколько запись базы подходит к сообщению.

    Берём лучшее из двух оценок:
    - ключевые слова: если в сообщении есть хотя бы одно, оценка 0.7,
      за каждое следующее совпадение +0.1 (но не больше 1);
    - похожесть сообщения на сам вопрос из базы (SequenceMatcher).
    """
    msg = normalize(message)
    hits = sum(1 for kw in entry["keywords"] if normalize(kw) in msg)
    kw_score = min(1.0, 0.7 + 0.1 * (hits - 1)) if hits else 0.0
    sim_score = SequenceMatcher(None, msg, normalize(entry["question"])).ratio()
    return max(kw_score, sim_score)


def has_keyword(message, entry):
    """True, если в сообщении есть хотя бы одно ключевое слово записи."""
    msg = normalize(message)
    return any(normalize(kw) in msg for kw in entry["keywords"])


def find_best(message, kb):
    """Возвращает (лучшая запись, её оценка). Если база пуста — (None, 0)."""
    best, best_score = None, 0.0
    for entry in kb:
        s = score(message, entry)
        if s > best_score:
            best, best_score = entry, s
    return best, best_score


def find_top(message, kb, n=3):
    """Возвращает n самых подходящих записей — их показываем нейросети как варианты."""
    ranked = sorted(kb, key=lambda e: score(message, e), reverse=True)
    return ranked[:n]
