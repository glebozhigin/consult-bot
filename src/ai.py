"""Подключение к нейросети GigaChat (Сбер).

Как это работает:
  1. Ключ авторизации из личного кабинета Сбера меняем на токен доступа
     (запрос POST /api/v2/oauth). Токен живёт 30 минут — храним его и
     получаем новый, когда старый истёк.
  2. С токеном отправляем историю сообщений в /chat/completions.

Настройки в файле .env:
    GIGACHAT_AUTH_KEY=...          — ключ авторизации (обязательно)
    GIGACHAT_MODEL=GigaChat        — модель (необязательно)
    GIGACHAT_SCOPE=GIGACHAT_API_PERS — для физлиц (необязательно)
    GIGACHAT_BASE_URL=https://gigachat.devices.sberbank.ru/api/v1 — адрес API (необязательно)

Серверы Сбера используют сертификат Минцифры. Файлы сертификатов кладутся
в папку certs/ рядом с ботом (см. README) — код подхватывает их сам.
"""

import json
import os
import ssl
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

TIMEOUT = 60
CERTS_DIR = Path(__file__).resolve().parent.parent / "certs"


class AIUnavailable(Exception):
    """Нейросеть не ответила: нет ключа, нет сети, ошибка сертификата или сервиса."""


def _ssl_context():
    """Обычные сертификаты системы + сертификаты Минцифры из папки certs/."""
    if os.environ.get("GIGACHAT_VERIFY_SSL", "true").lower() == "false":
        # Запасной вариант, если сертификат не ставится. Менее безопасно.
        return ssl._create_unverified_context()
    context = ssl.create_default_context()
    if CERTS_DIR.exists():
        for cert in CERTS_DIR.iterdir():
            if cert.suffix in (".crt", ".cer", ".pem"):
                context.load_verify_locations(cafile=str(cert))
    return context


_token = {"value": None, "expires": 0.0}  # токен и время, когда он истечёт


def _get_token():
    """Возвращает действующий токен доступа, при необходимости получает новый."""
    if _token["value"] and time.time() < _token["expires"] - 60:
        return _token["value"]

    auth_key = os.environ.get("GIGACHAT_AUTH_KEY", "").strip()
    if not auth_key or "сюда" in auth_key.lower():
        raise AIUnavailable("не задан GIGACHAT_AUTH_KEY в файле .env")

    url = os.environ.get("GIGACHAT_AUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth")
    scope = os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode({"scope": scope}).encode(),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),          # уникальный номер запроса
            "Authorization": f"Basic {auth_key}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as resp:
            data = json.load(resp)
    except Exception as err:
        raise AIUnavailable(f"не удалось получить токен: {err}") from err

    _token["value"] = data["access_token"]
    _token["expires"] = data.get("expires_at", 0) / 1000 or time.time() + 1800  # expires_at в миллисекундах
    return _token["value"]


def chat(messages, temperature=0.4):
    """Отправляет историю сообщений в GigaChat и возвращает текст ответа."""
    token = _get_token()
    base = os.environ.get("GIGACHAT_BASE_URL", "https://gigachat.devices.sberbank.ru/api/v1").rstrip("/")
    body = {
        "model": os.environ.get("GIGACHAT_MODEL", "GigaChat"),
        "messages": messages,
        "temperature": temperature,
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as resp:
            data = json.load(resp)
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as err:
        if err.code == 401:            # токен протух раньше времени — сбросим, в следующий раз получим новый
            _token["value"] = None
        raise AIUnavailable(f"GigaChat ответил ошибкой {err.code}") from err
    except Exception as err:
        raise AIUnavailable(str(err)) from err
