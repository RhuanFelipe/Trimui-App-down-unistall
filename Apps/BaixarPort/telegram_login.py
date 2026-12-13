#!/usr/bin/env python3
import json
import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
LIBS_DIR = os.path.join(APP_DIR, "libs")
if os.path.isdir(LIBS_DIR) and LIBS_DIR not in sys.path:
    sys.path.insert(0, LIBS_DIR)

from telethon.sync import TelegramClient
from telethon.sessions import StringSession


def main():
    cfg_path = os.path.join(APP_DIR, "telegram_config.json")
    if not os.path.isfile(cfg_path):
        print("Erro: telegram_config.json nao encontrado.")
        sys.exit(1)

    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    api_id = int(cfg["api_id"])
    api_hash = cfg["api_hash"]
    session_path = os.path.join(APP_DIR, cfg.get("session_name", "baixarport"))

    print("=== Login Telegram para BaixarPort ===")
    print("Informe seu telefone com DDI e DDD (ex: +5581999999999)")
    with TelegramClient(session_path, api_id, api_hash) as client:
        me = client.get_me()
        cfg["string_session"] = StringSession.save(client.session)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        print(f"\nConectado como: {me.first_name} (@{me.username or 'sem_user'})")
        print(f"Sessao salva em: {cfg_path}")
        print("Tudo pronto! Agora voce ja pode usar o BaixarPort no Trimui.")


if __name__ == "__main__":
    main()
