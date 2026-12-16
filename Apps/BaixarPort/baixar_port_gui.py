#!/usr/bin/env python3
import asyncio
import faulthandler
import glob
try:
    import fcntl
except ImportError:
    fcntl = None
import html
import json
import logging
import os
import re
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

faulthandler.enable()

import sdl2
import sdl2.ext

DRIVE_FOLDER_ID = "1MQfg2nV8Dctg6suejbnNL9vKwfzPwBju"
DRIVE_FOLDER_URL = f"https://drive.google.com/drive/folders/{DRIVE_FOLDER_ID}"
SD_ROOT = "/mnt/SDCARD"
APP_DIR = os.path.join(SD_ROOT, "Apps", "BaixarPort")
LIBS_DIR = os.path.join(APP_DIR, "libs")
if os.path.isdir(LIBS_DIR) and LIBS_DIR not in sys.path:
    sys.path.insert(0, LIBS_DIR)
TG_CONFIG_PATH = os.path.join(APP_DIR, "telegram_config.json")
TG_SOURCES_PATH = os.path.join(APP_DIR, "telegram_sources.json")
TG_PAGE_MSGS = 60
COVERS_DIR = os.path.join(APP_DIR, "covers")
TMP_ROOT = os.path.join(SD_ROOT, "Data", "ports", "_baixarport_tmp")
SEVEN_ZZ = os.path.join(SD_ROOT, "System", "bin", "7zz")
FONT_PATH = os.path.join(SD_ROOT, "System", "resources", "DejaVuSans.ttf")
if not os.path.isfile(FONT_PATH):
    FONT_PATH = os.path.join(SD_ROOT, "Apps", "PortMaster", "PortMaster", "pylibs", "resources", "DejaVuSans.ttf")

USER_AGENT = "Mozilla/5.0 (X11; Linux aarch64)"
W, H = 1280, 720

TITLE_OVERRIDES = {
    "berserkboy": "Berserk Boy",
    "deadcells": "Dead Cells",
    "godofwarbetrayal": "God of War: Betrayal",
    "gow collection": "God of War Collection",
    "gow collection vita": "God of War Collection",
    "horizonchase": "Horizon Chase",
    "katanazero": "Katana ZERO",
    "marvelcosmicinvasion": "MARVEL Cosmic Invasion",
    "samurai2": "Samurai II: Vengeance",
    "shadow_of_the_colossus_crossmix_trimui": "Shadow of the Colossus",
    "shadowgun": "Shadowgun",
    "strikers_charged_trimui": "Mario Strikers Charged",
    "tmnt shredders revenge": "TMNT: Shredder's Revenge",
    "wario land": "Wario Land: Shake It!",
}

# Colors (R, G, B, A) - Modern Dark Slate Theme
C_BG = (11, 14, 20, 255)
C_PANEL = (20, 25, 36, 255)
C_CARD = (24, 30, 44, 255)
C_CARD_SEL = (32, 42, 64, 255)
C_BORDER = (44, 54, 76, 255)
C_SHADOW = (4, 6, 10, 120)
C_TOPBAR = (16, 20, 30, 255)
C_ACCENT = (56, 132, 255, 255)
C_ACCENT_SOFT = (30, 58, 108, 255)
C_GREEN = (34, 197, 94, 255)
C_GREEN_DARK = (20, 74, 44, 255)
C_RED = (232, 68, 64, 255)
C_YELLOW = (245, 180, 45, 255)
C_TEXT = (244, 247, 252, 255)
C_MUTED = (146, 158, 178, 255)
C_BADGE = (36, 44, 62, 255)
CARD_PALETTE = [
    (28, 58, 108, 255),
    (26, 78, 68, 255),
    (74, 44, 104, 255),
    (96, 52, 34, 255),
    (36, 72, 96, 255),
    (82, 38, 66, 255),
]


def get_ssl_context():
    for ca_path in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/mnt/SDCARD/System/etc/ssl/certs/ca-certificates.crt",
    ):
        if os.path.isfile(ca_path):
            return ssl.create_default_context(cafile=ca_path)
    return ssl._create_unverified_context()


SSL_CTX = get_ssl_context()


UPDATE_FILENAME_RE = re.compile(
    r"\b(fix|hotfix|update|upd|atualizacao|atualização|patch|melhoria|melhorias|correcao|correção|repack|fixed|corrigido|melhorado|otimizado|addon|add-on|adicao|adição|dlc|v\d+(?:\.\d+)+|rev\d+)\b",
    re.I,
)
UPDATE_CAPTION_RE = re.compile(
    r"\b(melhoria|melhorias|atualiza[cç][aã]o|update|fix|hotfix|patch|corre[cç][aã]o|corrigido|otimiza[cç][aã]o|otimizado|jogar por cima|substituir|adiciona|adi[cç][aã]o)\b",
    re.I,
)
UPDATE_STRIP_RE = re.compile(
    r"\b(fix|hotfix|update|upd|atualizacao|atualização|patch|melhoria|melhorias|correcao|correção|repack|fixed|corrigido|melhorado|otimizado|addon|add-on|adicao|adição|dlc|v\d+(?:\.\d+)*|rev\d+)\b",
    re.I,
)


def detect_update_item(filename, caption=""):
    base = re.sub(r"\.(rar|zip|7z)(\.\d+)?$", "", filename or "", flags=re.I)
    norm_name = re.sub(r"[_\-\.]+", " ", base)
    if UPDATE_FILENAME_RE.search(norm_name):
        return True
    if caption and UPDATE_CAPTION_RE.search(caption):
        return True
    return False


def strip_update_tokens(title):
    s = re.sub(r"[_\-\.]+", " ", title or "")
    s = UPDATE_STRIP_RE.sub(" ", s)
    return " ".join(s.split())


def clean_display_title(filename):
    base = re.sub(r"\.(rar|zip|7z)$", "", filename, flags=re.I)
    low = base.lower().strip()
    if low in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[low]
    s = re.sub(r"[_\-]+", " ", base)
    s = re.sub(r"\b(crossmix|trimui|portmaster|tsp)\b", "", s, flags=re.I)
    s = " ".join(s.split())
    if s.lower() in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[s.lower()]
    return s[:1].upper() + s[1:] if s else filename


def file_ext_badge(filename):
    m = re.search(r"\.(rar|zip|7z)$", filename, flags=re.I)
    return m.group(1).upper() if m else "ARC"


def decode_drive_name(raw_name):
    s = raw_name.replace("\\x27", "'").replace("\\x22", '"').replace("\\x26", "&")
    s = s.replace("\\u0027", "'").replace("\\u0026", "&")
    return html.unescape(s)


def has_telegram_session():
    if not os.path.isfile(TG_CONFIG_PATH):
        return False
    try:
        with open(TG_CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        if cfg.get("string_session"):
            return True
        sess_name = cfg.get("session_name", "baixarport")
        return os.path.isfile(os.path.join(APP_DIR, f"{sess_name}.session"))
    except Exception:
        return False


def _create_telegram_client(reachable=None, quiet=False):
    if not os.path.isfile(TG_CONFIG_PATH):
        raise RuntimeError("telegram_config.json nao encontrado.")
    with open(TG_CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    api_id = int(cfg["api_id"])
    api_hash = cfg["api_hash"]
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    from telethon.network.connection.tcpabridged import ConnectionTcpAbridged
    tg_log = logging.getLogger("telethon")
    tg_log.setLevel(logging.INFO)
    if not tg_log.handlers:
        _h = logging.StreamHandler(sys.stdout)
        _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        tg_log.addHandler(_h)
    str_sess = cfg.get("string_session")
    if str_sess:
        session_arg = StringSession(str_sess)
    else:
        sess_path = os.path.join(APP_DIR, cfg.get("session_name", "baixarport"))
        if not os.path.isfile(f"{sess_path}.session"):
            raise RuntimeError("Sessao Telegram nao encontrada. Rode telegram_login.py no PC.")
        session_arg = sess_path

    dc_ip = getattr(session_arg, "server_address", None) or "149.154.175.53"
    dc_port = getattr(session_arg, "port", None) or 443
    dc_id = getattr(session_arg, "dc_id", None) or 1

    if reachable is None:
        candidates = [(dc_ip, dc_port)]
        if dc_id == 1:
            for alt_ip, alt_port in (("149.154.175.53", 443), ("149.154.175.50", 443), (dc_ip, 80)):
                if (alt_ip, alt_port) not in candidates:
                    candidates.append((alt_ip, alt_port))

        for cip, cport in candidates:
            try:
                with socket.create_connection((cip, cport), timeout=4):
                    reachable = (cip, cport)
                    break
            except Exception as se:
                print(f"[TG] TCP check {cip}:{cport} failed: {se}", flush=True)

        if reachable is None:
            try:
                with socket.create_connection(("drive.google.com", 443), timeout=4):
                    raise RuntimeError(f"Sem rota para Telegram ({dc_ip}:{dc_port}).")
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError("Sem conexao com a internet no Trimui. Verifique o Wi-Fi.")

    if str_sess and reachable != (dc_ip, dc_port):
        session_arg.set_dc(dc_id, reachable[0], reachable[1])

    if not quiet:
        print(f"[TG] Connecting to {reachable[0]}:{reachable[1]} (time={int(time.time())})...", flush=True)
    client = TelegramClient(
        session_arg,
        api_id,
        api_hash,
        connection=ConnectionTcpAbridged,
        timeout=15,
        connection_retries=2,
        retry_delay=1,
        receive_updates=False,
    )
    client._resolved_reachable = reachable
    return client


def split_multipart_name(filename):
    """Group multi-part archives (e.g. .part1.rar/.part2.rar, .zip.001, .z01, .r00)."""
    m = re.match(r"^(.+?)\.part(\d+)\.(rar|zip|7z)$", filename, re.I)
    if m:
        base, pnum, ext = m.group(1), int(m.group(2)), m.group(3).upper()
        canon = f"{base}.{m.group(3).lower()}"
        return canon.lower(), pnum, canon, ext

    m = re.match(r"^(.+?\.(zip|rar|7z))\.(\d{3})$", filename, re.I)
    if m:
        canon, ext, pnum = m.group(1), m.group(2).upper(), int(m.group(3))
        return canon.lower(), pnum, canon, ext

    m = re.match(r"^(.+?)\.([zr])(\d{2})$", filename, re.I)
    if m:
        base, kind, pnum = m.group(1), m.group(2).lower(), int(m.group(3))
        ext_low = "zip" if kind == "z" else "rar"
        canon = f"{base}.{ext_low}"
        return canon.lower(), pnum + 1, canon, ext_low.upper()

    m = re.match(r"^(.+?)\.(zip|rar|7z)$", filename, re.I)
    if m:
        return filename.lower(), 0, filename, m.group(2).upper()

    return None, 0, filename, "ARC"


def load_custom_tg_sources():
    if not os.path.isfile(TG_SOURCES_PATH):
        return []
    try:
        with open(TG_SOURCES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        out = []
        for entry in data:
            if isinstance(entry, dict) and entry.get("chat") not in (None, ""):
                chat = entry["chat"]
                label = str(entry.get("label") or chat).strip()
                out.append({"label": label, "chat": chat})
        return out
    except Exception:
        return []


def save_custom_tg_sources(entries):
    clean = [{"label": e["label"], "chat": e["chat"]} for e in entries]
    with open(TG_SOURCES_PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2, ensure_ascii=False)


def parse_tg_chat_target(chat_target):
    if chat_target in (None, "", "me"):
        return "me", None
    if isinstance(chat_target, int):
        return chat_target, None
    s = str(chat_target).strip()
    m = re.match(r"^(.+?)/(\d+)$", s)
    if m:
        base_raw, topic_id = m.group(1).strip(), int(m.group(2))
        if re.fullmatch(r"-?\d+", base_raw):
            return int(base_raw), topic_id
        return base_raw, topic_id
    if re.fullmatch(r"-?\d+", s):
        return int(s), None
    return s, None


def normalize_tg_chat_input(raw_text):
    txt = (raw_text or "").strip()
    if not txt:
        return None, ""
    mc = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/c/(\d+)(?:/(\d+))?(?:/.*)?$", txt, re.I)
    if mc:
        cid = int(f"-100{mc.group(1)}")
        if mc.group(2):
            tid = int(mc.group(2))
            return f"{cid}/{tid}", f"Grupo {cid} #{tid}"
        return cid, f"Grupo {cid}"
    m = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]+)(?:/(\d+))?(?:/.*)?$", txt, re.I)
    if m:
        uname = m.group(1)
        if uname.lower() in ("joinchat", "c"):
            return None, ""
        if m.group(2):
            tid = int(m.group(2))
            return f"@{uname}/{tid}", f"@{uname} #{tid}"
        return f"@{uname}", f"@{uname}"
    mt = re.fullmatch(r"(-?\d+)/(\d+)", txt)
    if mt:
        cid, tid = int(mt.group(1)), int(mt.group(2))
        return f"{cid}/{tid}", f"Grupo {cid} #{tid}"
    if re.fullmatch(r"-?\d+", txt):
        cid = int(txt)
        return cid, f"Grupo {cid}"
    mu = re.fullmatch(r"@?([A-Za-z0-9_]{3,})/(\d+)", txt)
    if mu:
        uname, tid = mu.group(1), int(mu.group(2))
        return f"@{uname}/{tid}", f"@{uname} #{tid}"
    uname = txt.lstrip("@")
    if re.fullmatch(r"[A-Za-z0-9_]{3,}", uname):
        return f"@{uname}", f"@{uname}"
    return None, ""


async def _resolve_tg_peer(client, chat_target):
    base_chat, _ = parse_tg_chat_target(chat_target)
    if base_chat in (None, "", "me"):
        return "me"
    try:
        return await client.get_input_entity(base_chat)
    except Exception:
        await client.get_dialogs(limit=100)
        return await client.get_input_entity(base_chat)


def _merge_tg_groups(groups, items_list):
    for gkey, grp in groups.items():
        parts = grp["parts"]
        parts.sort(key=lambda p: (p["part_num"], p["name"].lower()))
    items = []
    for gkey, grp in groups.items():
        parts = grp["parts"]
        total_sz = sum(p["size"] for p in parts)
        first = parts[0]
        latest_part = max(parts, key=lambda p: (p.get("date_ts", 0.0), p["tg_msg_id"]))
        latest_ts = latest_part.get("date_ts", 0.0)
        latest_msg_id = latest_part["tg_msg_id"]
        latest_date_str = latest_part.get("date_str", "-")
        combined_caption = "\n".join(
            dict.fromkeys(p.get("caption", "") for p in parts if p.get("caption"))
        )
        is_multi = len(parts) > 1
        badge = f"{len(parts)} PTS" if is_multi else grp["ext"]
        raw_name = grp["canon_name"] if is_multi else first["name"]
        items.append({
            "id": f"tg_{first['tg_msg_id']}",
            "tg_msg_id": latest_msg_id,
            "tg_chat": grp["chat"],
            "source": "telegram",
            "source_label": grp["source_label"],
            "name": raw_name,
            "title": clean_display_title(grp["canon_name"]),
            "ext": badge,
            "is_folder": False,
            "parts": parts,
            "size": total_sz,
            "date_str": latest_date_str,
            "date_ts": latest_ts,
            "caption": combined_caption,
            "is_update": detect_update_item(raw_name, combined_caption),
        })
    items.sort(key=lambda x: (-x.get("date_ts", 0.0), -x.get("tg_msg_id", 0)))
    return items


def fetch_telegram_files(chat_target="me", source_label="Telegram Salvos", offset_id=0, msg_limit=TG_PAGE_MSGS, existing_groups=None):
    async def _run():
        asyncio.get_running_loop().time = time.time
        client = _create_telegram_client()
        await client.connect()
        print(f"[TG] Connected! Fetching chat={chat_target} offset_id={offset_id}...", flush=True)
        try:
            if not await client.is_user_authorized():
                raise RuntimeError("Sessao Telegram expirada. Rode telegram_login.py no PC.")
            base_chat, topic_id = parse_tg_chat_target(chat_target)
            peer = await _resolve_tg_peer(client, base_chat)
            groups = dict(existing_groups) if existing_groups else {}
            seen_ids = set()
            for grp in groups.values():
                for p in grp["parts"]:
                    seen_ids.add(p["tg_msg_id"])

            scanned = 0
            min_msg_id = 0
            iter_kwargs = {"limit": msg_limit, "offset_id": offset_id}
            if topic_id is not None:
                iter_kwargs["reply_to"] = topic_id
            async for msg in client.iter_messages(peer, **iter_kwargs):
                scanned += 1
                if min_msg_id == 0 or msg.id < min_msg_id:
                    min_msg_id = msg.id
                if not msg.document or not msg.file:
                    continue
                if msg.id in seen_ids:
                    continue
                name = msg.file.name or ""
                gkey, pnum, canon_name, ext_badge = split_multipart_name(name)
                if not gkey:
                    continue
                seen_ids.add(msg.id)
                sz = msg.file.size or 0
                dt_str = msg.date.strftime("%d/%m/%Y") if msg.date else "-"
                dt_ts = msg.date.timestamp() if msg.date else 0.0
                msg_text = (getattr(msg, "raw_text", None) or getattr(msg, "message", None) or "").strip()
                part_entry = {
                    "tg_msg_id": msg.id,
                    "name": name,
                    "size": sz,
                    "part_num": pnum,
                    "date_str": dt_str,
                    "date_ts": dt_ts,
                    "caption": msg_text,
                }
                if gkey not in groups:
                    groups[gkey] = {
                        "canon_name": canon_name,
                        "ext": ext_badge,
                        "chat": chat_target,
                        "source_label": source_label,
                        "parts": [],
                    }
                groups[gkey]["parts"].append(part_entry)

            has_more = (scanned >= msg_limit and min_msg_id > 1)
            items = _merge_tg_groups(groups, None)
            return items, groups, min_msg_id, has_more
        finally:
            await client.disconnect()

    return asyncio.run(_run())


def fetch_drive_entries(folder_id):
    url = f"https://drive.google.com/drive/folders/{folder_id}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25, context=SSL_CTX) as resp:
        raw = resp.read().decode("utf-8", "ignore")

    unesc = raw.replace("\\x22", '"').replace("\\x5b", "[").replace("\\x5d", "]")
    pattern = rf'"([a-zA-Z0-9_-]{{25,45}})",\["{re.escape(folder_id)}"\],"([^"]+)","([^"]+)"'
    return re.findall(pattern, unesc)


def fetch_drive_files():
    matches = fetch_drive_entries(DRIVE_FOLDER_ID)
    seen = set()
    items = []
    for fid, raw_name, mime in matches:
        if fid in seen:
            continue
        seen.add(fid)
        name = decode_drive_name(raw_name)
        is_folder = "folder" in mime.lower()
        if not is_folder and not re.search(r"\.(zip|rar|7z)$", name, re.I):
            continue
        items.append({
            "id": fid,
            "name": name,
            "title": clean_display_title(name),
            "ext": "PASTA" if is_folder else file_ext_badge(name),
            "is_folder": is_folder,
            "caption": "",
            "is_update": detect_update_item(name, ""),
        })

    items.sort(key=lambda x: x["title"].lower())
    return items


def fetch_folder_archives(folder_id):
    matches = fetch_drive_entries(folder_id)
    seen = set()
    files = []
    for fid, raw_name, mime in matches:
        if fid in seen:
            continue
        seen.add(fid)
        if "folder" in mime.lower():
            continue
        name = decode_drive_name(raw_name)
        if re.search(r"\.(zip|rar|7z|\d{3})$", name, re.I):
            files.append({"id": fid, "name": name})
    files.sort(key=lambda x: x["name"].lower())
    return files


def get_free_sd_gb():
    try:
        st = os.statvfs(SD_ROOT)
        return (st.f_bavail * st.f_frsize) / (1024 ** 3)
    except Exception:
        return 0.0


def format_size(num_bytes):
    if not num_bytes or num_bytes < 0:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def parse_drive_html_error(body):
    low = body.lower()
    if "quota exceeded" in low or "too many users have viewed or downloaded" in low:
        return "Limite de download do Google Drive excedido para este arquivo."
    m_title = re.search(r"<title>(.*?)</title>", body, re.I | re.S)
    if m_title:
        title = html.unescape(" ".join(m_title.group(1).split()))
        if title:
            return f"Google Drive retornou HTML: {title}"
    return "Google Drive retornou HTML em vez do arquivo."


_COVER_STOPWORDS = {"the", "a", "an", "of", "and", "in", "on", "at", "to", "for", "super", "new", "my"}
_COVER_EDITION_RE = re.compile(
    r"\b(collection|hd|remastered|remake|definitive|edition|complete|vita|psp|ps2|ps1|dx|plus|deluxe|goty|ultimate|anniversary|trilogy|anthology|port|crossmix|trimui|tsp|beta|classic)\b",
    re.I,
)


def _build_cover_queries(title):
    queries = []

    def _add(s):
        s = " ".join(s.split()).strip(" :-–—")
        if s and s.lower() not in [q.lower() for q in queries]:
            queries.append(s)

    _add(title)
    no_sub = re.split(r"[:\-–—]", title, maxsplit=1)[0].strip()
    if len(no_sub) >= 4:
        _add(no_sub)

    stripped = _COVER_EDITION_RE.sub("", title)
    _add(stripped)
    if no_sub:
        _add(_COVER_EDITION_RE.sub("", no_sub))

    words = [w for w in re.sub(r"[^\w\s]", " ", stripped).split() if w]
    for n in range(len(words) - 1, 0, -1):
        cand_words = list(words[:n])
        while len(cand_words) > 1 and cand_words[-1].lower() in _COVER_STOPWORDS:
            cand_words.pop()
        cand = " ".join(cand_words)
        if len(cand_words) == 1 and (len(cand) < 5 or cand.lower() in _COVER_STOPWORDS):
            continue
        _add(cand)
    return queries


def _cover_title_matches(query, candidate_title):
    if not candidate_title:
        return False
    cand_low = candidate_title.lower()
    q_compact = re.sub(r"[^a-z0-9]", "", query.lower())
    c_compact = re.sub(r"[^a-z0-9]", "", cand_low)
    if q_compact and (q_compact in c_compact or c_compact in q_compact):
        return True
    q_words = [w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", query) if w.lower() not in _COVER_STOPWORDS]
    if not q_words:
        return True
    hits = sum(1 for w in q_words if w in cand_low)
    needed = len(q_words) if len(q_words) <= 2 else max(2, len(q_words) - 1)
    return hits >= needed


def _download_image_bytes(url, ua, timeout_sec):
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    img_bytes = urllib.request.urlopen(req, timeout=timeout_sec, context=SSL_CTX).read()
    return img_bytes if img_bytes and len(img_bytes) > 500 else None


def _fetch_steam_cover(q, rem_timeout):
    api = "https://store.steampowered.com/api/storesearch/?term=" + urllib.parse.quote(q) + "&l=english&cc=US"
    req = urllib.request.Request(api, headers={"User-Agent": USER_AGENT})
    data = json.loads(urllib.request.urlopen(req, timeout=rem_timeout(), context=SSL_CTX).read().decode("utf-8", "ignore"))
    s_items = data.get("items") or []
    for s_item in s_items[:3]:
        if not _cover_title_matches(q, s_item.get("name", "")):
            continue
        appid = s_item.get("id")
        if not appid:
            continue
        for img_url in (
            f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg",
            s_item.get("tiny_image"),
        ):
            if not img_url:
                continue
            try:
                img_bytes = _download_image_bytes(img_url, USER_AGENT, rem_timeout())
                if img_bytes:
                    return img_bytes
            except Exception:
                continue
    return None


def _fetch_wiki_cover(q, rem_timeout):
    try:
        w_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(q.replace(" ", "_"))
        req = urllib.request.Request(w_url, headers={"User-Agent": "BaixarPort/1.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=rem_timeout(), context=SSL_CTX).read().decode("utf-8", "ignore"))
        thumb = (data.get("thumbnail") or {}).get("source")
        if thumb:
            img_bytes = _download_image_bytes(thumb, "BaixarPort/1.0", rem_timeout())
            if img_bytes:
                return img_bytes
    except Exception:
        pass

    try:
        s_url = (
            "https://en.wikipedia.org/w/api.php?action=query&format=json"
            "&generator=search&gsrlimit=3&prop=pageimages&pithumbsize=600"
            "&gsrsearch=" + urllib.parse.quote(f"{q} video game")
        )
        req = urllib.request.Request(s_url, headers={"User-Agent": "BaixarPort/1.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=rem_timeout(), context=SSL_CTX).read().decode("utf-8", "ignore"))
        pages = list(((data.get("query") or {}).get("pages") or {}).values())
        pages.sort(key=lambda p: p.get("index", 99))
        for page in pages:
            thumb = (page.get("thumbnail") or {}).get("source")
            if thumb and _cover_title_matches(q, page.get("title", "")):
                img_bytes = _download_image_bytes(thumb, "BaixarPort/1.0", rem_timeout())
                if img_bytes:
                    return img_bytes
    except Exception:
        pass
    return None


def fetch_cover_for_item(item, max_seconds=10.0):
    os.makedirs(COVERS_DIR, exist_ok=True)
    out_path = os.path.join(COVERS_DIR, f"{item['id']}.jpg")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 500:
        return out_path

    deadline = time.time() + max_seconds
    def rem_timeout():
        return min(3.0, max(0.5, deadline - time.time()))

    queries = _build_cover_queries(item["title"])
    for q in queries:
        if time.time() >= deadline:
            break
        try:
            img_bytes = _fetch_steam_cover(q, rem_timeout)
            if img_bytes:
                with open(out_path, "wb") as f:
                    f.write(img_bytes)
                return out_path
        except Exception:
            pass

        if time.time() >= deadline:
            break
        try:
            img_bytes = _fetch_wiki_cover(q, rem_timeout)
            if img_bytes:
                with open(out_path, "wb") as f:
                    f.write(img_bytes)
                return out_path
        except Exception:
            pass

    return None


class EvdevInput:
    def __init__(self):
        self.fds = []
        self.grabbed_fds = []
        self.last_repeat_t = {}
        self.abs_trig_state = {}
        for path in sorted(glob.glob("/dev/input/event*")):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                self.fds.append(fd)
                if fcntl is not None:
                    try:
                        keybits = bytearray(96)
                        fcntl.ioctl(fd, 0x80604521, keybits)
                        has_power = bool(keybits[14] & (1 << 4))
                        has_gamepad = bool(keybits[38] & 1)
                        if has_power and not has_gamepad:
                            fcntl.ioctl(fd, 0x40044590, 1)
                            self.grabbed_fds.append(fd)
                            print(f"[INPUT] Grabbed power key device: {path}", flush=True)
                    except Exception:
                        pass
            except Exception:
                pass

    def close(self):
        for fd in self.grabbed_fds:
            try:
                if fcntl is not None:
                    fcntl.ioctl(fd, 0x40044590, 0)
            except Exception:
                pass
        self.grabbed_fds = []
        for fd in self.fds:
            try:
                os.close(fd)
            except Exception:
                pass
        self.fds = []

    def poll(self):
        actions = []
        if not self.fds:
            return actions
        readable, _, _ = select.select(self.fds, [], [], 0)
        now = time.time()
        for fd in readable:
            try:
                data = os.read(fd, 24 * 16)
            except BlockingIOError:
                continue
            except Exception:
                continue
            for off in range(0, len(data) - 23, 24):
                _, _, ev_type, code, value = struct.unpack("llHHi", data[off:off + 24])
                act = None
                if ev_type == 1 and value in (1, 2):
                    if code == 116:
                        if value == 1:
                            actions.append("POWER")
                        continue
                    if value == 2:
                        if now - self.last_repeat_t.get(code, 0) < 0.11:
                            continue
                        self.last_repeat_t[code] = now
                    else:
                        self.last_repeat_t[code] = now + 0.15
                    act = {
                        103: "UP", 544: "UP",
                        108: "DOWN", 545: "DOWN",
                        105: "LEFT", 546: "LEFT",
                        106: "RIGHT", 547: "RIGHT",
                        28: "A", 57: "A", 305: "A",
                        1: "B", 14: "B", 304: "B", 316: "B",
                        307: "Y",
                        308: "X",
                        310: "L1",
                        311: "R1",
                        312: "L2",
                        313: "R2",
                        314: "SELECT",
                        315: "START",
                    }.get(code)
                elif ev_type == 3:
                    if code == 17:
                        act = "UP" if value < 0 else ("DOWN" if value > 0 else None)
                    elif code == 16:
                        act = "LEFT" if value < 0 else ("RIGHT" if value > 0 else None)
                    elif code in (2, 10):
                        pressed = (value > 64)
                        prev = self.abs_trig_state.get((fd, "L2"), False)
                        self.abs_trig_state[(fd, "L2")] = pressed
                        if pressed and not prev:
                            act = "L2"
                    elif code in (5, 9):
                        pressed = (value > 64)
                        prev = self.abs_trig_state.get((fd, "R2"), False)
                        self.abs_trig_state[(fd, "R2")] = pressed
                        if pressed and not prev:
                            act = "R2"
                if act:
                    actions.append(act)
        return actions


def find_ci_child(parent, target_lower):
    if not os.path.isdir(parent):
        return None
    for entry in os.listdir(parent):
        if entry.lower() == target_lower:
            full = os.path.join(parent, entry)
            if os.path.isdir(full):
                return full
    return None


SAVE_DIR_NAMES = {
    "save", "saves", "savedata", "savegames", "savegame",
    "slots", "profile", "profiles", "userdata",
}
SAVE_FILE_EXTS = {".sav", ".srm", ".dsv", ".eep", ".fla", ".sra"}
GAME_SUBDIR_NAMES = {
    "bin", "lib", "libs", "data", "gamedata", "assets", "saves", "save",
    "savedata", "media", "runtime", "compat", "logs", "sdk", "config",
    "conf", "licenses", "console-preparer", "backup", "share", "vendor",
}


def _norm_match_key(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _extract_data_dirs_from_sh(sh_path):
    found = []
    data_root = os.path.join(SD_ROOT, "Data", "ports")
    if not os.path.isdir(data_root):
        return found
    try:
        with open(sh_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(4096)
    except Exception:
        return found

    candidates = []
    for m in re.finditer(r'PORT_ID\s*=\s*["\']?([A-Za-z0-9_.-]+)["\']?', head):
        candidates.append(m.group(1))
    for m in re.finditer(r'Data/ports/([A-Za-z0-9_.-]+)', head, re.I):
        val = m.group(1)
        if "$" not in val:
            candidates.append(val)

    existing_map = {
        e.lower(): os.path.join(data_root, e)
        for e in os.listdir(data_root)
        if os.path.isdir(os.path.join(data_root, e))
    }
    for cand in candidates:
        low = cand.lower()
        if low in existing_map and existing_map[low] not in found:
            found.append(existing_map[low])
    return found


def find_installed_port_match(title, filename=""):
    raw_cands = [title or ""]
    if filename:
        raw_cands.append(clean_display_title(filename))
    stripped = strip_update_tokens(title or "")
    if stripped:
        raw_cands.append(stripped)
    if filename:
        stripped_fn = strip_update_tokens(clean_display_title(filename))
        if stripped_fn:
            raw_cands.append(stripped_fn)

    bases = []
    for rc in raw_cands:
        k = _norm_match_key(rc)
        if k and k not in bases:
            bases.append(k)
    if not bases:
        return None

    def _keys_match(base, stem):
        if len(base) >= 4 and len(stem) >= 4:
            return base in stem or stem in base
        if len(base) >= 2 and len(stem) >= 2:
            return base == stem
        return False

    roms_dir = os.path.join(SD_ROOT, "Roms", "PORTS")
    data_root = os.path.join(SD_ROOT, "Data", "ports")
    sh_files = []
    data_dirs = []

    if os.path.isdir(roms_dir):
        for f in os.listdir(roms_dir):
            if not f.lower().endswith(".sh"):
                continue
            stem = _norm_match_key(os.path.splitext(f)[0])
            if any(_keys_match(b, stem) for b in bases):
                full_sh = os.path.join(roms_dir, f)
                sh_files.append(full_sh)
                for dd in _extract_data_dirs_from_sh(full_sh):
                    if dd not in data_dirs:
                        data_dirs.append(dd)

    if os.path.isdir(data_root):
        for entry in os.listdir(data_root):
            full_dd = os.path.join(data_root, entry)
            if not os.path.isdir(full_dd) or entry.startswith("_"):
                continue
            stem = _norm_match_key(entry)
            if any(_keys_match(b, stem) for b in bases):
                if full_dd not in data_dirs:
                    data_dirs.append(full_dd)

    if not sh_files and not data_dirs:
        return None
    label = os.path.splitext(os.path.basename(sh_files[0]))[0] if sh_files else os.path.basename(data_dirs[0])
    return {
        "sh_files": sh_files,
        "data_dirs": data_dirs,
        "label": label,
    }


def _is_save_file(filename):
    low = filename.lower()
    _, ext = os.path.splitext(low)
    if ext in SAVE_FILE_EXTS or ".state" in low:
        return True
    if re.match(r"^(save|slot|profile|userdata).*\.(dat|bin|json|xml|txt|sav|srm)$", low):
        return True
    return False


def backup_port_saves(data_dirs, backup_root):
    saved_count = 0
    if not data_dirs:
        return 0
    os.makedirs(backup_root, exist_ok=True)
    for dd in data_dirs:
        if not os.path.isdir(dd):
            continue
        dir_key = os.path.basename(dd)
        for root, dirs, files in os.walk(dd):
            rel_root = os.path.relpath(root, dd)
            parts_low = [p.lower() for p in rel_root.split(os.sep) if p != "."]
            in_save_dir = any(p in SAVE_DIR_NAMES for p in parts_low)
            for fname in files:
                if in_save_dir or _is_save_file(fname):
                    src_f = os.path.join(root, fname)
                    rel_f = fname if rel_root == "." else os.path.join(rel_root, fname)
                    dst_f = os.path.join(backup_root, dir_key, rel_f)
                    os.makedirs(os.path.dirname(dst_f), exist_ok=True)
                    shutil.copy2(src_f, dst_f)
                    saved_count += 1
    return saved_count


def restore_port_saves(backup_root, target_data_dirs):
    restored = 0
    if not os.path.isdir(backup_root) or not target_data_dirs:
        return 0
    target_by_low = {os.path.basename(d).lower(): d for d in target_data_dirs}
    fallback_dir = target_data_dirs[0]

    for dir_key in os.listdir(backup_root):
        src_base = os.path.join(backup_root, dir_key)
        if not os.path.isdir(src_base):
            continue
        dst_base = target_by_low.get(dir_key.lower(), fallback_dir)
        for root, _, files in os.walk(src_base):
            rel_root = os.path.relpath(root, src_base)
            for fname in files:
                src_f = os.path.join(root, fname)
                rel_f = fname if rel_root == "." else os.path.join(rel_root, fname)
                dst_f = os.path.join(dst_base, rel_f)
                os.makedirs(os.path.dirname(dst_f), exist_ok=True)
                shutil.copy2(src_f, dst_f)
                restored += 1
    return restored


def _count_files_in_dir(d):
    total = 0
    for _, _, files in os.walk(d):
        total += len(files)
    return total


def analyze_extracted_payload(extract_dir, installed_info=None):
    def has_sd_tree(d):
        return any(find_ci_child(d, f) for f in ("roms", "data", "imgs"))

    def has_sh(d):
        return any(f.lower().endswith(".sh") and os.path.isfile(os.path.join(d, f)) for f in os.listdir(d))

    payload_root = None
    if has_sd_tree(extract_dir) or has_sh(extract_dir):
        payload_root = extract_dir
    else:
        entries = [
            os.path.join(extract_dir, e)
            for e in os.listdir(extract_dir)
            if e != "__MACOSX" and os.path.isdir(os.path.join(extract_dir, e))
        ]
        files_at_root = [
            e for e in os.listdir(extract_dir)
            if e != "__MACOSX" and os.path.isfile(os.path.join(extract_dir, e))
        ]
        if len(entries) == 1 and not files_at_root:
            sub = entries[0]
            sub_name_low = os.path.basename(sub).lower()
            if has_sd_tree(sub) or has_sh(sub):
                payload_root = sub
            elif installed_info and installed_info.get("data_dirs"):
                if sub_name_low not in GAME_SUBDIR_NAMES:
                    payload_root = sub
                else:
                    payload_root = extract_dir

    if payload_root and (has_sd_tree(payload_root) or has_sh(payload_root)):
        roms_dir = find_ci_child(payload_root, "roms")
        ports_rom_dir = find_ci_child(roms_dir, "ports") if roms_dir else None
        has_any_sh = has_sh(payload_root) or (ports_rom_dir is not None and has_sh(ports_rom_dir))

        data_dir = find_ci_child(payload_root, "data")
        ports_data_dir = find_ci_child(data_dir, "ports") if data_dir else None
        has_game_data = False
        if ports_data_dir:
            for e in os.listdir(ports_data_dir):
                ep = os.path.join(ports_data_dir, e)
                if os.path.isdir(ep) and _count_files_in_dir(ep) >= 2:
                    has_game_data = True
                    break
        if not has_game_data:
            handled_dirs = {"roms", "data", "imgs", "__macosx"}
            for e in os.listdir(payload_root):
                ep = os.path.join(payload_root, e)
                if os.path.isdir(ep) and e.lower() not in handled_dirs and _count_files_in_dir(ep) >= 2:
                    has_game_data = True
                    break

        is_full = bool(has_any_sh and has_game_data)
        return ("full" if is_full else "patch_tree"), payload_root, is_full

    if installed_info and installed_info.get("data_dirs"):
        return "patch_loose", (payload_root or extract_dir), False

    return None, None, False


def find_sd_payload_root(extract_dir):
    mode, root, _ = analyze_extracted_payload(extract_dir, installed_info=None)
    return ("unified", root) if root else (None, None)


def move_merge_tree(src_dir, dst_dir):
    moved = 0
    os.makedirs(dst_dir, exist_ok=True)
    for entry in os.listdir(src_dir):
        src_p = os.path.join(src_dir, entry)
        dst_p = os.path.join(dst_dir, entry)
        if os.path.isdir(src_p):
            if not os.path.exists(dst_p):
                shutil.move(src_p, dst_p)
                moved += 1
            else:
                moved += move_merge_tree(src_p, dst_p)
        else:
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            moved += 1
    return moved


def install_extracted_payload(layout, payload_root):
    installed_sh = []
    touched_data_dirs = []
    total_items = 0

    roms_dst = os.path.join(SD_ROOT, "Roms", "PORTS")
    data_dst = os.path.join(SD_ROOT, "Data", "ports")
    imgs_dst = os.path.join(SD_ROOT, "Imgs", "PORTS")
    os.makedirs(roms_dst, exist_ok=True)
    os.makedirs(data_dst, exist_ok=True)
    os.makedirs(imgs_dst, exist_ok=True)

    # 1. Handle SD-tree subfolders (Roms/PORTS, Data/ports, Imgs/PORTS) if present
    roms_dir = find_ci_child(payload_root, "roms")
    if roms_dir:
        ports_rom_dir = find_ci_child(roms_dir, "ports")
        if ports_rom_dir:
            new_sh = [f for f in os.listdir(ports_rom_dir) if f.lower().endswith(".sh")]
            total_items += move_merge_tree(ports_rom_dir, roms_dst)
            for fname in new_sh:
                try:
                    os.chmod(os.path.join(roms_dst, fname), 0o755)
                except Exception:
                    pass
                installed_sh.append(fname)

    data_dir = find_ci_child(payload_root, "data")
    if data_dir:
        ports_data_dir = find_ci_child(data_dir, "ports")
        if ports_data_dir:
            for e in os.listdir(ports_data_dir):
                if os.path.isdir(os.path.join(ports_data_dir, e)):
                    dd = os.path.join(data_dst, e)
                    if dd not in touched_data_dirs:
                        touched_data_dirs.append(dd)
            total_items += move_merge_tree(ports_data_dir, data_dst)

    imgs_dir = find_ci_child(payload_root, "imgs")
    if imgs_dir:
        ports_imgs_dir = find_ci_child(imgs_dir, "ports")
        if ports_imgs_dir:
            total_items += move_merge_tree(ports_imgs_dir, imgs_dst)

    # 2. Also handle PortMaster flat layout items (.sh, images, game folders) at payload_root
    handled_dirs = {"roms", "data", "imgs", "__macosx"}
    for entry in os.listdir(payload_root):
        src_p = os.path.join(payload_root, entry)
        low = entry.lower()
        if os.path.isfile(src_p) and low.endswith(".sh"):
            dst_p = os.path.join(roms_dst, entry)
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            try:
                os.chmod(dst_p, 0o755)
            except Exception:
                pass
            installed_sh.append(entry)
            total_items += 1
        elif os.path.isfile(src_p) and low.endswith((".png", ".jpg", ".jpeg")):
            dst_p = os.path.join(imgs_dst, entry)
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            total_items += 1
        elif os.path.isdir(src_p) and low not in handled_dirs:
            dst_p = os.path.join(data_dst, entry)
            if dst_p not in touched_data_dirs:
                touched_data_dirs.append(dst_p)
            if not os.path.exists(dst_p):
                shutil.move(src_p, dst_p)
                total_items += 1
            else:
                total_items += move_merge_tree(src_p, dst_p)

    cache_db = os.path.join(SD_ROOT, "Roms", "PORTS", "PORTS_cache7.db")
    if os.path.exists(cache_db):
        try:
            os.remove(cache_db)
        except Exception:
            pass

    return total_items, installed_sh, touched_data_dirs


def install_patch_loose(payload_root, target_data_dir, installed_sh_stems):
    installed_sh = []
    total_items = 0
    roms_dst = os.path.join(SD_ROOT, "Roms", "PORTS")
    imgs_dst = os.path.join(SD_ROOT, "Imgs", "PORTS")
    os.makedirs(target_data_dir, exist_ok=True)
    os.makedirs(roms_dst, exist_ok=True)
    os.makedirs(imgs_dst, exist_ok=True)

    for entry in os.listdir(payload_root):
        if entry == "__MACOSX":
            continue
        src_p = os.path.join(payload_root, entry)
        low = entry.lower()
        if os.path.isfile(src_p) and low.endswith(".sh"):
            dst_p = os.path.join(roms_dst, entry)
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            try:
                os.chmod(dst_p, 0o755)
            except Exception:
                pass
            installed_sh.append(entry)
            total_items += 1
        elif (
            os.path.isfile(src_p)
            and low.endswith((".png", ".jpg", ".jpeg"))
            and _norm_match_key(os.path.splitext(entry)[0]) in installed_sh_stems
        ):
            dst_p = os.path.join(imgs_dst, entry)
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            total_items += 1
        elif os.path.isdir(src_p):
            total_items += move_merge_tree(src_p, os.path.join(target_data_dir, entry))
        else:
            dst_p = os.path.join(target_data_dir, entry)
            if os.path.exists(dst_p):
                os.remove(dst_p)
            shutil.move(src_p, dst_p)
            total_items += 1

    cache_db = os.path.join(SD_ROOT, "Roms", "PORTS", "PORTS_cache7.db")
    if os.path.exists(cache_db):
        try:
            os.remove(cache_db)
        except Exception:
            pass

    return total_items, installed_sh, [target_data_dir]


class DownloadCancelled(Exception):
    pass


class InstallRunner:
    def __init__(self, on_progress, cancel_ev, on_proc=None):
        self.on_progress = on_progress
        self.cancel_ev = cancel_ev
        self.on_proc = on_proc
        self._step = ""
        self._pct = 0.0

    def _emit(self, step=None, pct=None, detail=None):
        if step is not None:
            self._step = step
        if pct is not None:
            self._pct = pct
        self.on_progress(self._step, self._pct, detail if detail is not None else "")

    def _download_telegram_file(self, msg_id, dest_path, chat_target="me"):
        async def _run():
            asyncio.get_running_loop().time = time.time
            if self.cancel_ev.is_set():
                raise DownloadCancelled()
            client = _create_telegram_client()
            await client.connect()
            clients = [client]
            worker_tasks = []
            watcher_task = None
            try:
                if self.cancel_ev.is_set():
                    raise DownloadCancelled()
                if not await client.is_user_authorized():
                    raise RuntimeError("Sessao Telegram expirada. Rode telegram_login.py no PC.")
                peer = await _resolve_tg_peer(client, chat_target)
                msg = await client.get_messages(peer, ids=msg_id)
                if not msg or not msg.document:
                    raise RuntimeError("Arquivo nao encontrado no Telegram.")

                doc = msg.document
                total = doc.size or 0
                start_t = time.time()
                last_ui_t = 0.0
                received = 0

                def _update_ui(done_bytes):
                    nonlocal last_ui_t
                    if self.cancel_ev.is_set():
                        return
                    now = time.time()
                    if now - last_ui_t >= 0.2 or (total and done_bytes >= total):
                        last_ui_t = now
                        elapsed = max(now - start_t, 0.1)
                        speed = done_bytes / elapsed
                        if total > 0:
                            pct = min(100.0, done_bytes * 100.0 / total)
                            det = f"{format_size(done_bytes)} / {format_size(total)}  ({format_size(speed)}/s)"
                        else:
                            pct = self._pct
                            det = f"Baixado: {format_size(done_bytes)}  ({format_size(speed)}/s)"
                        self._emit(pct=pct, detail=det)

                async def _watch_cancel():
                    while not self.cancel_ev.is_set():
                        await asyncio.sleep(0.15)
                    for wt in worker_tasks:
                        wt.cancel()
                    for c in list(clients):
                        try:
                            await c.disconnect()
                        except Exception:
                            pass

                watcher_task = asyncio.create_task(_watch_cancel())

                if total <= 2 * 1024 * 1024:
                    def _small_cb(r, t):
                        if self.cancel_ev.is_set():
                            raise DownloadCancelled()
                        _update_ui(r)
                    t_dl = asyncio.create_task(client.download_media(msg, file=dest_path, progress_callback=_small_cb))
                    worker_tasks.append(t_dl)
                    try:
                        await t_dl
                    except asyncio.CancelledError:
                        if self.cancel_ev.is_set():
                            raise DownloadCancelled()
                        raise
                    return

                extra_count = 5 if total >= 10 * 1024 * 1024 else 3
                reachable = getattr(client, "_resolved_reachable", None)
                extra_clients = [_create_telegram_client(reachable=reachable, quiet=True) for _ in range(extra_count)]
                conn_res = await asyncio.gather(
                    *(ec.connect() for ec in extra_clients),
                    return_exceptions=True,
                )
                for ec, res in zip(extra_clients, conn_res):
                    if not isinstance(res, Exception) and not self.cancel_ev.is_set():
                        clients.append(ec)
                    else:
                        try:
                            await ec.disconnect()
                        except Exception:
                            pass

                if self.cancel_ev.is_set():
                    raise DownloadCancelled()

                n_workers = len(clients)
                part_size = 512 * 1024
                stride = n_workers * part_size
                print(f"[TG] Downloading {total} bytes with {n_workers} parallel worker(s)", flush=True)

                with open(dest_path, "wb", buffering=part_size) as f:
                    async def _worker(w_idx, w_client):
                        nonlocal received
                        cur_off = w_idx * part_size
                        if cur_off >= total:
                            return
                        async for chunk in w_client._iter_download(
                            doc,
                            offset=cur_off,
                            stride=stride,
                            chunk_size=part_size,
                            request_size=part_size,
                            msg_data=(peer, msg_id),
                        ):
                            if self.cancel_ev.is_set():
                                raise DownloadCancelled()
                            f.seek(cur_off)
                            f.write(chunk)
                            cur_off += stride
                            received += len(chunk)
                            _update_ui(received)

                    worker_tasks = [asyncio.create_task(_worker(i, c)) for i, c in enumerate(clients)]
                    try:
                        await asyncio.gather(*worker_tasks)
                    except asyncio.CancelledError:
                        if self.cancel_ev.is_set():
                            raise DownloadCancelled()
                        raise
                    if self.cancel_ev.is_set():
                        raise DownloadCancelled()
                    f.flush()
            finally:
                if watcher_task is not None and not watcher_task.done():
                    watcher_task.cancel()
                for c in clients:
                    try:
                        await c.disconnect()
                    except Exception:
                        pass

        asyncio.run(_run())

    def _stream_to_file(self, resp, dest_path):
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        start_t = time.time()
        last_ui_t = 0.0
        with open(dest_path, "wb", buffering=262144) as f:
            while True:
                if self.cancel_ev.is_set():
                    raise DownloadCancelled()
                chunk = resp.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if now - last_ui_t >= 0.2 or (total and downloaded >= total):
                    last_ui_t = now
                    elapsed = max(now - start_t, 0.1)
                    speed = downloaded / elapsed
                    if total > 0:
                        self._emit(
                            pct=min(100.0, downloaded * 100.0 / total),
                            detail=f"{format_size(downloaded)} / {format_size(total)}  ({format_size(speed)}/s)",
                        )
                    else:
                        self._emit(detail=f"Baixado: {format_size(downloaded)}  ({format_size(speed)}/s)")

    def _download_single(self, fid, dest_path):
        if self.cancel_ev.is_set():
            raise DownloadCancelled()
        url = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=45, context=SSL_CTX) as resp:
            if self.cancel_ev.is_set():
                raise DownloadCancelled()
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in ctype:
                body = resp.read().decode("utf-8", "ignore")
                m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', body)
                m_conf = re.search(r'name="confirm"\s+value="([^"]+)"', body)
                if not m_uuid:
                    raise RuntimeError(parse_drive_html_error(body))
                conf = m_conf.group(1) if m_conf else "t"
                url2 = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm={conf}&uuid={m_uuid.group(1)}"
                with urllib.request.urlopen(urllib.request.Request(url2, headers={"User-Agent": USER_AGENT}), timeout=45, context=SSL_CTX) as resp2:
                    ctype2 = (resp2.headers.get("Content-Type") or "").lower()
                    if "text/html" in ctype2:
                        body2 = resp2.read().decode("utf-8", "ignore")
                        raise RuntimeError(parse_drive_html_error(body2))
                    self._stream_to_file(resp2, dest_path)
            else:
                self._stream_to_file(resp, dest_path)

    def _extract_archive(self, archive_path, extract_dir):
        if self.cancel_ev.is_set():
            raise DownloadCancelled()
        proc = subprocess.Popen(
            [SEVEN_ZZ, "x", "-y", "-bsp1", f"-o{extract_dir}", archive_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if self.on_proc:
            self.on_proc(proc)
        try:
            while True:
                if self.cancel_ev.is_set():
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    proc.wait()
                    raise DownloadCancelled()
                ch = proc.stdout.read(64)
                if not ch:
                    break
                m = re.findall(rb"(\d+)%", ch)
                if m:
                    pct = float(m[-1])
                    self._emit(
                        pct=min(100.0, pct),
                        detail=f"Extraindo {os.path.basename(archive_path)}: {int(pct)}%",
                    )
            rc = proc.wait()
            if self.cancel_ev.is_set():
                raise DownloadCancelled()
            if rc != 0:
                raise RuntimeError(f"Erro na extracao de {os.path.basename(archive_path)} (codigo {rc}).")
        finally:
            if self.on_proc:
                self.on_proc(None)

    def run(self, item):
        fid = item["id"]
        name = item["name"]
        src_name = item.get("source_label") or ("Telegram Salvos" if item.get("source") == "telegram" else "Google Drive")
        self._emit(step=f"1/3 Baixando do {src_name}...", pct=0.0, detail=name)

        shutil.rmtree(TMP_ROOT, ignore_errors=True)
        os.makedirs(TMP_ROOT, exist_ok=True)
        extract_dir = os.path.join(TMP_ROOT, "extracted")
        os.makedirs(extract_dir, exist_ok=True)

        if item.get("source") == "telegram":
            chat_target = item.get("tg_chat", "me")
            parts = item.get("parts") or [{"tg_msg_id": item["tg_msg_id"], "name": name}]
            if len(parts) > 1:
                downloaded_paths = []
                total_f = len(parts)
                for i, pentry in enumerate(parts, 1):
                    if self.cancel_ev.is_set():
                        raise DownloadCancelled()
                    self._emit(step=f"1/3 Baixando parte {i}/{total_f}...", pct=0.0, detail=pentry["name"])
                    dest = os.path.join(TMP_ROOT, pentry["name"])
                    self._download_telegram_file(pentry["tg_msg_id"], dest, chat_target=chat_target)
                    downloaded_paths.append(dest)
                part1 = [p for p in downloaded_paths if re.search(r"\.(part0*1\.rar|001)$", p, re.I)]
                if not part1:
                    part1 = [p for p in downloaded_paths if re.search(r"\.(zip|rar|7z)$", p, re.I)]
                to_extract = part1[:1] if part1 else downloaded_paths[:1]
            else:
                archive_path = os.path.join(TMP_ROOT, parts[0]["name"])
                self._download_telegram_file(parts[0]["tg_msg_id"], archive_path, chat_target=chat_target)
                to_extract = [archive_path]
        elif item.get("is_folder"):
            files = fetch_folder_archives(fid)
            if not files:
                raise RuntimeError("Nenhum arquivo .rar/.zip/.7z encontrado dentro da pasta.")
            downloaded_paths = []
            total_f = len(files)
            for i, fentry in enumerate(files, 1):
                if self.cancel_ev.is_set():
                    raise DownloadCancelled()
                self._emit(step=f"1/3 Baixando parte {i}/{total_f}...", pct=0.0, detail=fentry["name"])
                dest = os.path.join(TMP_ROOT, fentry["name"])
                self._download_single(fentry["id"], dest)
                downloaded_paths.append(dest)
            part1 = [p for p in downloaded_paths if re.search(r"\.(part0*1\.rar|001)$", p, re.I)]
            to_extract = part1 if part1 else downloaded_paths
        else:
            archive_path = os.path.join(TMP_ROOT, name)
            self._download_single(fid, archive_path)
            to_extract = [archive_path]

        if self.cancel_ev.is_set():
            raise DownloadCancelled()

        self._emit(step="2/3 Descompactando arquivo...", pct=0.0, detail="Isso pode levar alguns minutos em arquivos grandes.")
        for arc in to_extract:
            self._extract_archive(arc, extract_dir)

        if self.cancel_ev.is_set():
            raise DownloadCancelled()

        self._emit(step="3/3 Analisando e instalando no cartao SD...", pct=92.0, detail="Verificando instalacao existente e saves")
        installed_info = find_installed_port_match(item.get("title", ""), name)
        mode, payload_root, is_full_port = analyze_extracted_payload(extract_dir, installed_info=installed_info)
        if not payload_root:
            if item.get("is_update") and not installed_info:
                raise RuntimeError("Melhoria/patch sem port base instalado no SD.")
            raise RuntimeError("Estrutura nao reconhecida (esperado Roms/Data/Imgs ou .sh).")

        saves_backup_dir = os.path.join(TMP_ROOT, "saves_backup")
        saved_count = 0
        if installed_info and installed_info.get("data_dirs"):
            self._emit(step="3/3 Preservando saves do port...", pct=94.0, detail="Copiando saves antes de atualizar")
            saved_count = backup_port_saves(installed_info["data_dirs"], saves_backup_dir)

        self._emit(step="3/3 Organizando pastas no cartao SD...", pct=96.0, detail="Movendo arquivos para o cartao SD")
        if mode == "patch_loose":
            target_dir = installed_info["data_dirs"][0]
            sh_stems = {
                _norm_match_key(os.path.splitext(os.path.basename(p))[0])
                for p in installed_info.get("sh_files", [])
            }
            total_items, installed_sh, touched_data_dirs = install_patch_loose(
                payload_root, target_dir, sh_stems
            )
        else:
            total_items, installed_sh, touched_data_dirs = install_extracted_payload(mode, payload_root)

        if total_items == 0:
            raise RuntimeError("Nenhum arquivo valido de port encontrado.")

        restored_count = 0
        if saved_count > 0:
            restore_targets = touched_data_dirs or (installed_info.get("data_dirs") if installed_info else [])
            restored_count = restore_port_saves(saves_backup_dir, restore_targets)

        try:
            os.sync()
        except Exception:
            pass
        print(
            f"[INSTALL] mode={mode} full={is_full_port} installed={bool(installed_info)} "
            f"root={payload_root} items={total_items} sh={installed_sh} saves={saved_count}->{restored_count}",
            flush=True,
        )
        shutil.rmtree(TMP_ROOT, ignore_errors=True)

        if installed_info and is_full_port:
            if restored_count > 0:
                return f"Port atualizado por cima! {restored_count} arquivo(s) de save preservado(s)."
            return "Port completo atualizado por cima do port instalado!"
        if installed_info and not is_full_port:
            if restored_count > 0:
                return f"Melhoria aplicada! {total_items} arquivo(s) movido(s) e {restored_count} save(s) preservado(s)."
            return f"Melhoria/adicao aplicada! {total_items} arquivo(s) atualizado(s)."
        return f"Port instalado com sucesso! ({total_items} item(ns))"
        sh_txt = ", ".join(installed_sh) if installed_sh else item["title"]
        return f"Instalado: {sh_txt}"


class AppGUI:
    def __init__(self):
        sdl2.ext.init(controller=False)
        self.window = sdl2.ext.Window(
            "Baixar Port",
            size=(W, H),
            flags=sdl2.SDL_WINDOW_FULLSCREEN_DESKTOP,
        )
        self.renderer = sdl2.ext.renderer.Renderer(self.window)
        try:
            self.renderer.blendmode = sdl2.SDL_BLENDMODE_BLEND
        except Exception:
            pass
        sdl2.ext.renderer.set_texture_scale_quality("linear")
        self.window.show()
        self._rrect_insets_cache = {}

        self.font_lg = sdl2.ext.FontTTF(FONT_PATH, 26, (255, 255, 255, 255))
        self.font_md = sdl2.ext.FontTTF(FONT_PATH, 20, (255, 255, 255, 255))
        self.font_sm = sdl2.ext.FontTTF(FONT_PATH, 16, (255, 255, 255, 255))
        self.text_cache = {}
        self.cover_cache = {}
        self.cover_pending = {}
        self.cover_sem = threading.Semaphore(3)
        self.details_cache = {}
        self.details_pending = set()

        self.evdev = EvdevInput()
        self.all_items = []
        self.items = []
        self.idx = 0
        self.scroll = 0
        self.grid_cols = 3
        self.grid_rows = 2
        self.visible_cards = self.grid_cols * self.grid_rows
        self.focus_area = "GRID"  # GRID or NAV
        self.nav_idx = 0  # 0: Fontes, 1: + Grupo, 2: Buscar, 3: Atualizar

        self.search_query = ""
        self.kb_mode = "SEARCH"  # SEARCH or ADD_SOURCE
        self.kb_row = 0
        self.kb_col = 0
        self.kb_rows = [
            list("ABCDEFGHIJ"),
            list("KLMNOPQRST"),
            list("UVWXYZ0123"),
            list("456789") + ["ESPACO", "APAGAR", "LIMPAR", "OK"],
        ]
        self.kb_rows_source = [
            list("abcdefghij"),
            list("klmnopqrst"),
            list("uvwxyz0123"),
            list("456789@._/-"),
            ["ESPACO", "APAGAR", "LIMPAR", "OK"],
        ]
        self.source_input = ""
        self.source_error = ""

        self.custom_sources = load_custom_tg_sources()
        self.sources = self._build_sources_list()
        self.source_idx = 0
        self.source_menu_idx = 0
        self.source_cache = {}
        self.loading_more = False
        self.has_more = False
        self.next_offset_id = 0

        self.state = "LOADING"  # LOADING, LIST, CONFIRM, SEARCH, SOURCES, PROGRESS, DONE, ERROR
        self.status_msg = "Conectando..."
        self.error_msg = ""
        self.progress_step = ""
        self.progress_pct = 0.0
        self.progress_detail = ""
        self.lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.active_proc = None
        self.install_seq = 0
        self.screen_off = False
        self.saved_led_scale = None
        self.running = True

    def draw_rect(self, x, y, w, h, color, fill=True):
        if fill:
            self.renderer.fill((x, y, w, h), color)
        else:
            self.renderer.draw_rect((x, y, w, h), color)

    def _get_rrect_insets(self, r):
        insets = self._rrect_insets_cache.get(r)
        if insets is None:
            insets = []
            r_sq = (r - 0.5) ** 2
            for dy in range(r):
                dist_y = r - 0.5 - dy
                dx = int(r - (max(0.0, r_sq - dist_y * dist_y) ** 0.5) + 0.5)
                insets.append(dx)
            self._rrect_insets_cache[r] = insets
        return insets

    def _fill_rounded_raw(self, x, y, w, h, r, color):
        if w <= 0 or h <= 0:
            return
        r = max(0, min(r, w // 2, h // 2))
        if r <= 1:
            self.renderer.fill((x, y, w, h), color)
            return
        insets = self._get_rrect_insets(r)
        rects = []
        for dy, dx in enumerate(insets):
            rw = w - dx * 2
            if rw > 0:
                rects.append((x + dx, y + dy, rw, 1))
                rects.append((x + dx, y + h - 1 - dy, rw, 1))
        mid_h = h - r * 2
        if mid_h > 0:
            rects.append((x, y + r, w, mid_h))
        self.renderer.fill(rects, color)

    def draw_rounded_rect(self, x, y, w, h, r, color, border_color=None, border_thickness=1, shadow=False):
        if shadow:
            self._fill_rounded_raw(x + 2, y + 4, w, h, r, C_SHADOW)
        if border_color is not None and border_thickness > 0:
            self._fill_rounded_raw(x, y, w, h, r, border_color)
            t = border_thickness
            self._fill_rounded_raw(x + t, y + t, w - t * 2, h - t * 2, max(0, r - t), color)
        else:
            self._fill_rounded_raw(x, y, w, h, r, color)

    def draw_text(self, text, x, y, font, color=C_TEXT, max_w=None, align="left"):
        if not text or not font:
            return
        text = str(text)
        key = (id(font), text)
        tex = self.text_cache.get(key)
        if tex is None:
            if len(self.text_cache) > 500:
                self.text_cache.clear()
            try:
                surf = font.render_text(text)
                if not surf:
                    return
                tex = sdl2.ext.renderer.Texture(self.renderer, surf)
            except Exception:
                return
            self.text_cache[key] = tex
        sdl2.SDL_SetTextureColorMod(tex.tx, color[0], color[1], color[2])
        tw, th = tex.size
        if tw <= 0 or th <= 0:
            return
        if max_w and tw > max_w:
            tw = max_w
        dx = x
        if align == "right":
            dx = x - tw
        elif align == "center":
            dx = x - tw // 2
        self.renderer.copy(tex, srcrect=(0, 0, tw, th), dstrect=(dx, y, tw, th))

    def _measure_text_w(self, text, font):
        if not text or not font:
            return 0
        key = (id(font), str(text))
        tex = self.text_cache.get(key)
        if tex is None:
            try:
                surf = font.render_text(str(text))
                if not surf:
                    return len(text) * 10
                tex = sdl2.ext.renderer.Texture(self.renderer, surf)
                if len(self.text_cache) > 500:
                    self.text_cache.clear()
                self.text_cache[key] = tex
            except Exception:
                return len(text) * 10
        return tex.size[0]

    def draw_text_wrapped(self, text, x, y, font, color=C_TEXT, max_w=360, max_lines=2, line_h=24):
        words = str(text or "").split()
        if not words:
            return
        lines = []
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip() if cur else w
            if self._measure_text_w(cand, font) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                    cur = w
                else:
                    lines.append(w)
                    cur = ""
                if len(lines) >= max_lines:
                    break
        if cur and len(lines) < max_lines:
            lines.append(cur)
        elif cur and len(lines) == max_lines:
            last = lines[-1]
            while last and self._measure_text_w(last + "...", font) > max_w:
                last = last[:-1].rstrip()
            lines[-1] = (last + "...") if last else "..."
        for idx_l, line in enumerate(lines[:max_lines]):
            self.draw_text(line, x, y + idx_l * line_h, font, color, max_w=max_w)

    def get_cover_texture(self, item):
        fid = item["id"]
        with self.lock:
            if fid in self.cover_cache:
                return self.cover_cache[fid]
        path = os.path.join(COVERS_DIR, f"{fid}.jpg")
        if os.path.isfile(path) and os.path.getsize(path) > 500:
            try:
                surf = sdl2.ext.image.load_img(path)
                if not surf:
                    raise RuntimeError("empty surface")
                tex = sdl2.ext.renderer.Texture(self.renderer, surf)
                with self.lock:
                    self.cover_cache[fid] = tex
                return tex
            except Exception:
                with self.lock:
                    self.cover_cache[fid] = None
                return None
        with self.lock:
            if fid not in self.cover_pending:
                self.cover_pending[fid] = time.time()
                threading.Thread(target=self._bg_fetch_cover, args=(item,), daemon=True).start()
        return None

    def _bg_fetch_cover(self, item):
        fid = item["id"]
        with self.cover_sem:
            res = fetch_cover_for_item(item)
        with self.lock:
            self.cover_pending.pop(fid, None)
            if not res:
                self.cover_cache[fid] = None

    def draw_generic_cover(self, item, x, y, w, h, compact=False):
        pal_idx = sum(ord(c) for c in (item.get("title") or "P")) % len(CARD_PALETTE)
        bg_col = CARD_PALETTE[pal_idx]
        self.draw_rect(x, y, w, h, bg_col)
        self.draw_rect(x + 8, y + 8, w - 16, h - 16, (255, 255, 255, 28), fill=False)
        cx = x + w // 2
        if compact:
            words = re.findall(r"[A-Za-z0-9]+", item.get("title") or "PORT")
            initials = "".join(w[0].upper() for w in words[:3]) or "PT"
            self.draw_text(initials, cx, y + h // 2 - 22, self.font_lg, C_TEXT, align="center")
            self.draw_text("TRIMUI PORT", cx, y + h // 2 + 12, self.font_sm, (215, 225, 240, 255), align="center")
        else:
            badge = item.get("ext") or "PORT"
            self.draw_rect(cx - 48, y + 48, 96, 30, C_ACCENT_SOFT)
            self.draw_rect(cx - 48, y + 48, 96, 30, C_ACCENT, fill=False)
            self.draw_text(badge, cx, y + 54, self.font_sm, C_TEXT, align="center")
            self.draw_text(item["title"], cx, y + 104, self.font_lg, C_TEXT, max_w=w - 48, align="center")
            self.draw_text("Port Trimui Smart Pro", cx, y + 150, self.font_sm, (215, 225, 240, 255), max_w=w - 48, align="center")

    def get_item_details(self, item):
        fid = item["id"]
        with self.lock:
            if fid in self.details_cache:
                return self.details_cache[fid]
            need_fetch = fid not in self.details_pending
            if need_fetch:
                self.details_pending.add(fid)
        if need_fetch:
            threading.Thread(target=self._bg_fetch_details, args=(item,), daemon=True).start()
        return None

    def _head_drive_file(self, fid):
        url = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10, context=SSL_CTX) as resp:
            sz = int(resp.headers.get("Content-Length") or 0)
            lm = resp.headers.get("Last-Modified") or ""
            return sz, lm

    def _check_installed_on_sd(self, item):
        return bool(find_installed_port_match(item.get("title", ""), item.get("name", "")))

    def refresh_installed_flags(self):
        for it in self.all_items:
            inst = self._check_installed_on_sd(it)
            it["installed"] = inst
            if it["id"] in self.details_cache:
                self.details_cache[it["id"]]["installed"] = inst

    def _bg_fetch_details(self, item):
        fid = item["id"]
        if item.get("source") == "telegram":
            sz = item.get("size", 0)
            parts_list = item.get("parts") or []
            if len(parts_list) > 1:
                part_strs = [f"{p['name']} ({format_size(p['size'])})" for p in parts_list]
            else:
                part_strs = [item["name"]]
            installed = self._check_installed_on_sd(item)
            with self.lock:
                self.details_cache[fid] = {
                    "size_str": format_size(sz) if sz > 0 else "Desconhecido",
                    "date_str": item.get("date_str", "-"),
                    "parts": part_strs,
                    "installed": installed,
                }
            return

        total_bytes = 0
        last_mod = ""
        parts = []
        try:
            if item.get("is_folder"):
                files = fetch_folder_archives(fid)
                for fentry in files:
                    sz, lm = self._head_drive_file(fentry["id"])
                    total_bytes += sz
                    if lm and not last_mod:
                        last_mod = lm
                    parts.append(f"{fentry['name']} ({format_size(sz)})")
            else:
                total_bytes, last_mod = self._head_drive_file(fid)
                parts.append(item["name"])
        except Exception:
            pass

        date_str = "-"
        if last_mod:
            try:
                dt = parsedate_to_datetime(last_mod)
                date_str = dt.strftime("%d/%m/%Y")
            except Exception:
                date_str = last_mod[:16]

        installed = self._check_installed_on_sd(item)
        with self.lock:
            self.details_cache[fid] = {
                "size_str": format_size(total_bytes) if total_bytes > 0 else "Desconhecido",
                "date_str": date_str,
                "parts": parts,
                "installed": installed,
            }

    def _build_sources_list(self):
        srcs = []
        if has_telegram_session():
            srcs.append({
                "id": "tg:me",
                "kind": "telegram",
                "chat": "me",
                "label": "Telegram Salvos",
                "removable": False,
            })
            for cs in self.custom_sources:
                chat_val = cs["chat"]
                srcs.append({
                    "id": f"tg:{chat_val}",
                    "kind": "telegram",
                    "chat": chat_val,
                    "label": cs["label"],
                    "removable": True,
                })
        srcs.append({
            "id": "drive",
            "kind": "drive",
            "chat": None,
            "label": "Google Drive",
            "removable": False,
        })
        return srcs

    def current_source(self):
        if not self.sources:
            self.sources = self._build_sources_list()
        if self.source_idx >= len(self.sources):
            self.source_idx = 0
        return self.sources[self.source_idx]

    def select_source(self, s_idx, force_refresh=False):
        if 0 <= s_idx < len(self.sources):
            self.source_idx = s_idx
        self.search_query = ""
        self.loading_more = False
        self.start_fetch_list(force_refresh=force_refresh)

    def add_custom_source(self, raw_text):
        chat_val, label = normalize_tg_chat_input(raw_text)
        if chat_val is None:
            self.source_error = "Link invalido. Use @canal, t.me/canal ou ID (-100...)."
            return False
        if not has_telegram_session():
            self.source_error = "Sessao Telegram nao configurada (telegram_config.json)."
            return False
        for existing in self.custom_sources:
            if str(existing["chat"]).lower() == str(chat_val).lower():
                self.sources = self._build_sources_list()
                for idx_s, s in enumerate(self.sources):
                    if s["id"] == f"tg:{existing['chat']}":
                        self.select_source(idx_s, force_refresh=True)
                        return True
                return True
        self.custom_sources.append({"label": label, "chat": chat_val})
        save_custom_tg_sources(self.custom_sources)
        self.sources = self._build_sources_list()
        for idx_s, s in enumerate(self.sources):
            if s["id"] == f"tg:{chat_val}":
                self.select_source(idx_s, force_refresh=True)
                return True
        return True

    def remove_custom_source(self, menu_idx):
        if not (0 <= menu_idx < len(self.sources)):
            return
        target = self.sources[menu_idx]
        if not target.get("removable"):
            return
        cur_id = self.current_source()["id"]
        self.custom_sources = [
            cs for cs in self.custom_sources
            if f"tg:{cs['chat']}" != target["id"]
        ]
        save_custom_tg_sources(self.custom_sources)
        self.source_cache.pop(target["id"], None)
        self.sources = self._build_sources_list()
        self.source_menu_idx = min(self.source_menu_idx, len(self.sources))
        if cur_id == target["id"]:
            self.select_source(0)
        else:
            for i_s, s in enumerate(self.sources):
                if s["id"] == cur_id:
                    self.source_idx = i_s
                    break

    def start_fetch_list(self, force_refresh=False):
        src = self.current_source()
        if not force_refresh and src["id"] in self.source_cache:
            cached = self.source_cache[src["id"]]
            with self.lock:
                self.all_items = list(cached["items"])
                self.has_more = cached["has_more"]
                self.next_offset_id = cached["next_offset_id"]
                self.loading_more = False
                self.refresh_installed_flags()
                self.apply_search_filter()
                self.state = "LIST" if self.all_items else "ERROR"
                if not self.all_items:
                    self.error_msg = f"Nenhum arquivo .rar, .zip ou .7z em {src['label']}."
            return
        self.state = "LOADING"
        self.has_more = False
        self.next_offset_id = 0
        self.loading_more = False
        self.status_msg = f"Buscando lista de ports em {src['label']}..."
        threading.Thread(target=self._bg_fetch_list, args=(src,), daemon=True).start()

    def _bg_fetch_list(self, src):
        try:
            if src["kind"] == "telegram":
                groups = {}
                offset_id = 0
                has_more = True
                items = []
                batches = 0
                while has_more and batches < 3 and not items:
                    items, groups, min_id, has_more = fetch_telegram_files(
                        chat_target=src["chat"],
                        source_label=src["label"],
                        offset_id=offset_id,
                        msg_limit=TG_PAGE_MSGS,
                        existing_groups=groups,
                    )
                    offset_id = min_id
                    batches += 1
                self.source_cache[src["id"]] = {
                    "groups": groups,
                    "items": list(items),
                    "next_offset_id": offset_id,
                    "has_more": has_more,
                }
            else:
                items = fetch_drive_files()
                offset_id = 0
                has_more = False
                self.source_cache[src["id"]] = {
                    "groups": {},
                    "items": list(items),
                    "next_offset_id": 0,
                    "has_more": False,
                }
            with self.lock:
                if self.current_source()["id"] != src["id"]:
                    return
                self.all_items = items
                self.has_more = has_more
                self.next_offset_id = offset_id
                self.refresh_installed_flags()
                self.apply_search_filter()
                if self.all_items:
                    self.state = "LIST"
                else:
                    self.state = "ERROR"
                    self.error_msg = f"Nenhum arquivo .rar, .zip ou .7z encontrado em {src['label']}."
        except Exception as e:
            with self.lock:
                if self.current_source()["id"] != src["id"]:
                    return
                self.state = "ERROR"
                self.error_msg = f"Falha ao conectar em {src['label']}: {e}"

    def start_load_more(self):
        src = self.current_source()
        if src["kind"] != "telegram" or not self.has_more or self.loading_more:
            return
        with self.lock:
            self.loading_more = True
            self.apply_search_filter(preserve_pos=True)
        threading.Thread(target=self._bg_load_more, args=(src,), daemon=True).start()

    def _bg_load_more(self, src):
        try:
            cached = self.source_cache.get(src["id"]) or {}
            groups = dict(cached.get("groups") or {})
            offset_id = cached.get("next_offset_id", 0)
            has_more = cached.get("has_more", False)
            items = list(cached.get("items") or [])
            prev_len = len(items)
            batches = 0
            while has_more and batches < 3 and len(items) == prev_len:
                items, groups, min_id, has_more = fetch_telegram_files(
                    chat_target=src["chat"],
                    source_label=src["label"],
                    offset_id=offset_id,
                    msg_limit=TG_PAGE_MSGS,
                    existing_groups=groups,
                )
                offset_id = min_id
                batches += 1
            self.source_cache[src["id"]] = {
                "groups": groups,
                "items": list(items),
                "next_offset_id": offset_id,
                "has_more": has_more,
            }
            with self.lock:
                self.loading_more = False
                if self.current_source()["id"] != src["id"]:
                    return
                self.all_items = items
                self.has_more = has_more
                self.next_offset_id = offset_id
                self.refresh_installed_flags()
                self.apply_search_filter(preserve_pos=True)
        except Exception as e:
            with self.lock:
                self.loading_more = False
                if self.current_source()["id"] == src["id"]:
                    self.apply_search_filter(preserve_pos=True)
                    self.state = "ERROR"
                    self.error_msg = f"Falha ao carregar mais em {src['label']}: {e}"

    def start_install(self, item):
        with self.lock:
            self.install_seq += 1
            my_seq = self.install_seq
            self.cancel_event = threading.Event()
            cancel_ev = self.cancel_event
            self.state = "PROGRESS"
            src_name = item.get("source_label") or ("Telegram Salvos" if item.get("source") == "telegram" else "Google Drive")
            self.progress_step = f"1/3 Baixando do {src_name}..."
            self.progress_pct = 0.0
            self.progress_detail = item["name"]
        threading.Thread(target=self._bg_install, args=(item, my_seq, cancel_ev), daemon=True).start()

    def cancel_install(self):
        with self.lock:
            self.cancel_event.set()
            proc = self.active_proc
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
            self.state = "LIST"

    def _bg_install(self, item, my_seq, cancel_ev):
        def _on_progress(step, pct, detail):
            with self.lock:
                if self.install_seq == my_seq and not cancel_ev.is_set():
                    self.progress_step = step
                    self.progress_pct = pct
                    self.progress_detail = detail

        def _on_proc(proc):
            with self.lock:
                self.active_proc = proc

        try:
            runner = InstallRunner(_on_progress, cancel_ev, _on_proc)
            status_msg = runner.run(item)
            with self.lock:
                if self.install_seq == my_seq and not cancel_ev.is_set():
                    self.refresh_installed_flags()
                    self.progress_pct = 100.0
                    self.state = "DONE"
                    self.status_msg = status_msg
        except DownloadCancelled:
            with self.lock:
                is_cur = (self.install_seq == my_seq)
            if is_cur:
                shutil.rmtree(TMP_ROOT, ignore_errors=True)
        except Exception as e:
            with self.lock:
                still_active = (self.install_seq == my_seq and not cancel_ev.is_set())
                if still_active:
                    self.state = "ERROR"
                    self.error_msg = str(e)
            if still_active:
                shutil.rmtree(TMP_ROOT, ignore_errors=True)

    def apply_search_filter(self, preserve_pos=False):
        q = self.search_query.strip().lower()
        if not q:
            self.items = list(self.all_items)
            if self.has_more and self.current_source()["kind"] == "telegram":
                self.items.append({
                    "id": "__LOAD_MORE__",
                    "is_load_more": True,
                    "title": "Carregando mais..." if self.loading_more else "Carregar mais ports...",
                    "ext": "MAIS",
                    "installed": False,
                    "name": "Buscar lote anterior no Telegram",
                })
        else:
            self.items = [
                it for it in self.all_items
                if q in it["title"].lower()
                or q in it["name"].lower()
                or q in it.get("caption", "").lower()
            ]
        if preserve_pos and self.items:
            self.idx = max(0, min(self.idx, len(self.items) - 1))
            max_row_scroll = max(0, ((len(self.items) - 1) // self.grid_cols - self.grid_rows + 1) * self.grid_cols)
            self.scroll = max(0, min((self.scroll // self.grid_cols) * self.grid_cols, max_row_scroll))
        else:
            self.idx = 0
            self.scroll = 0
            self.focus_area = "GRID" if self.items else "NAV"

    def set_screen_off(self, off):
        if off == self.screen_off:
            return
        dispdbg = "/sys/kernel/debug/dispdbg"
        led_path = "/sys/class/led_anim/max_scale"
        if off:
            if os.path.isfile(led_path):
                try:
                    with open(led_path, "r") as f:
                        self.saved_led_scale = f.read().strip()
                except Exception:
                    self.saved_led_scale = None
            try:
                for name, val in (("name", "lcd0"), ("command", "setbl"), ("param", "0"), ("start", "1")):
                    with open(os.path.join(dispdbg, name), "w") as f:
                        f.write(val)
            except Exception:
                pass
            try:
                if os.path.isfile(led_path):
                    with open(led_path, "w") as f:
                        f.write("0")
            except Exception:
                pass
            self.screen_off = True
        else:
            try:
                for name, val in (("name", "lcd0"), ("command", "setbl"), ("param", "255"), ("start", "1")):
                    with open(os.path.join(dispdbg, name), "w") as f:
                        f.write(val)
            except Exception:
                pass
            try:
                if os.path.isfile(led_path):
                    scale = self.saved_led_scale
                    if not scale:
                        try:
                            out = subprocess.check_output(["/usr/trimui/bin/shmvar", "10"], timeout=1).decode().strip()
                            scale = str(int(out) * 4)
                        except Exception:
                            scale = "40"
                    with open(led_path, "w") as f:
                        f.write(scale)
            except Exception:
                pass
            self.screen_off = False

    def handle_action(self, act):
        if act == "POWER":
            self.set_screen_off(not self.screen_off)
            return
        if self.screen_off:
            return
        if self.state == "LIST":
            if act == "Y":
                self.kb_mode = "SEARCH"
                self.kb_row = 0
                self.kb_col = 0
                self.state = "SEARCH"
                return
            if act in ("L2", "R2", "SELECT"):
                self.source_menu_idx = 0
                self.state = "SOURCES"
                return
            if act == "X":
                self.start_fetch_list(force_refresh=True)
                return

            total = len(self.items)
            if self.focus_area == "NAV":
                if act == "LEFT":
                    self.nav_idx = (self.nav_idx - 1) % 4
                elif act == "RIGHT":
                    self.nav_idx = (self.nav_idx + 1) % 4
                elif act == "DOWN" and total > 0:
                    self.focus_area = "GRID"
                elif act in ("A", "START"):
                    if self.nav_idx == 0:
                        self.source_menu_idx = 0
                        self.state = "SOURCES"
                    elif self.nav_idx == 1:
                        self.kb_mode = "ADD_SOURCE"
                        self.source_input = ""
                        self.source_error = ""
                        self.kb_row = 0
                        self.kb_col = 0
                        self.state = "SEARCH"
                    elif self.nav_idx == 2:
                        self.kb_mode = "SEARCH"
                        self.kb_row = 0
                        self.kb_col = 0
                        self.state = "SEARCH"
                    elif self.nav_idx == 3:
                        self.start_fetch_list(force_refresh=True)
                elif act == "B":
                    if self.search_query:
                        self.search_query = ""
                        self.apply_search_filter()
                    elif total > 0:
                        self.focus_area = "GRID"
                    else:
                        self.running = False
                return

            if total == 0:
                self.focus_area = "NAV"
                if act == "B":
                    if self.search_query:
                        self.search_query = ""
                        self.apply_search_filter()
                    else:
                        self.running = False
                return

            if act == "LEFT":
                if self.idx > 0:
                    self.idx -= 1
            elif act == "RIGHT":
                if self.idx < total - 1:
                    self.idx += 1
            elif act == "UP":
                if self.idx >= self.grid_cols:
                    self.idx -= self.grid_cols
                else:
                    self.focus_area = "NAV"
            elif act == "DOWN":
                if self.idx + self.grid_cols < total:
                    self.idx += self.grid_cols
                elif self.idx // self.grid_cols < (total - 1) // self.grid_cols:
                    self.idx = total - 1
            elif act == "L1":
                self.idx = max(0, self.idx - self.visible_cards)
            elif act == "R1":
                self.idx = min(total - 1, self.idx + self.visible_cards)
            elif act in ("A", "START"):
                if self.items[self.idx].get("is_load_more"):
                    self.start_load_more()
                else:
                    self.state = "CONFIRM"
            elif act == "B":
                if self.search_query:
                    self.search_query = ""
                    self.apply_search_filter()
                else:
                    self.running = False

            cur_row = self.idx // self.grid_cols
            top_row = self.scroll // self.grid_cols
            if cur_row < top_row:
                self.scroll = cur_row * self.grid_cols
            elif cur_row >= top_row + self.grid_rows:
                self.scroll = (cur_row - self.grid_rows + 1) * self.grid_cols

        elif self.state == "SOURCES":
            # Row 0 is "+ Adicionar Grupo / Canal (Telegram)", rows 1..N are self.sources
            total_rows = len(self.sources) + 1
            if act == "UP":
                self.source_menu_idx = (self.source_menu_idx - 1) % total_rows
            elif act == "DOWN":
                self.source_menu_idx = (self.source_menu_idx + 1) % total_rows
            elif act in ("A", "START"):
                if self.source_menu_idx == 0:
                    self.kb_mode = "ADD_SOURCE"
                    self.source_input = ""
                    self.source_error = ""
                    self.kb_row = 0
                    self.kb_col = 0
                    self.state = "SEARCH"
                else:
                    self.select_source(self.source_menu_idx - 1)
            elif act == "Y":
                if self.source_menu_idx > 0:
                    self.remove_custom_source(self.source_menu_idx - 1)
            elif act in ("B", "L2", "R2", "SELECT"):
                self.state = "LIST" if self.all_items else "ERROR"

        elif self.state == "SEARCH":
            rows = self.kb_rows_source if self.kb_mode == "ADD_SOURCE" else self.kb_rows
            if act == "UP":
                self.kb_row = (self.kb_row - 1) % len(rows)
                self.kb_col = min(self.kb_col, len(rows[self.kb_row]) - 1)
            elif act == "DOWN":
                self.kb_row = (self.kb_row + 1) % len(rows)
                self.kb_col = min(self.kb_col, len(rows[self.kb_row]) - 1)
            elif act == "LEFT":
                self.kb_col = (self.kb_col - 1) % len(rows[self.kb_row])
            elif act == "RIGHT":
                self.kb_col = (self.kb_col + 1) % len(rows[self.kb_row])
            elif act == "A":
                key = rows[self.kb_row][self.kb_col]
                if self.kb_mode == "ADD_SOURCE":
                    self.source_error = ""
                    if key == "ESPACO":
                        pass
                    elif key == "APAGAR":
                        self.source_input = self.source_input[:-1]
                    elif key == "LIMPAR":
                        self.source_input = ""
                    elif key == "OK":
                        self.add_custom_source(self.source_input)
                        return
                    else:
                        self.source_input += key
                else:
                    if key == "ESPACO":
                        self.search_query += " "
                    elif key == "APAGAR":
                        self.search_query = self.search_query[:-1]
                    elif key == "LIMPAR":
                        self.search_query = ""
                    elif key == "OK":
                        self.apply_search_filter()
                        self.state = "LIST"
                        return
                    else:
                        self.search_query += key
                    self.apply_search_filter()
            elif act in ("B", "Y"):
                if self.kb_mode == "ADD_SOURCE":
                    self.state = "SOURCES"
                else:
                    self.apply_search_filter()
                    self.state = "LIST"

        elif self.state == "CONFIRM":
            cur = self.items[self.idx]
            if act in ("A", "START") and (not cur.get("installed") or cur.get("is_update")):
                self.start_install(cur)
            elif act == "X" and cur.get("installed"):
                self.start_install(cur)
            elif act in ("B", "A", "START"):
                self.state = "LIST"

        elif self.state == "PROGRESS":
            if act == "B":
                self.cancel_install()

        elif self.state == "DONE":
            if act in ("L2", "R2", "SELECT"):
                self.source_menu_idx = 0
                self.state = "SOURCES"
                return
            if act in ("A", "B", "START"):
                if self.items:
                    self.state = "LIST"
                else:
                    self.running = False

        elif self.state == "ERROR":
            if act in ("A", "START", "L2", "R2", "SELECT"):
                self.source_menu_idx = 0
                self.state = "SOURCES"
            elif act == "X":
                self.start_fetch_list(force_refresh=True)
            elif act == "B":
                if self.items:
                    self.state = "LIST"
                else:
                    self.running = False

        elif self.state == "LOADING":
            if act == "B":
                self.running = False

    def _draw_border(self, x, y, w, h, color, thickness=2):
        for t in range(thickness):
            self.draw_rect(x + t, y + t, w - t * 2, h - t * 2, color, fill=False)

    def render(self):
        self.renderer.clear(C_BG)

        src = self.current_source()
        src_label = src["label"]
        short_src = src_label if len(src_label) <= 17 else (src_label[:15] + "..")
        n_ports = len(self.all_items) if not self.search_query.strip() else len(self.items)
        free_gb = get_free_sd_gb()

        # Top Play Store Navigation Bar
        self.draw_rect(0, 0, W, 74, C_TOPBAR)
        self.draw_rect(0, 73, W, 1, C_BORDER)
        self.draw_rounded_rect(24, 15, 44, 44, 12, C_GREEN, shadow=True)
        self.draw_text("BP", 46, 23, self.font_md, C_TEXT, align="center")
        self.draw_text("Baixar Port", 78, 12, self.font_lg, C_TEXT)
        self.draw_text(f"SD: {free_gb:.1f} GB", 78, 44, self.font_sm, C_GREEN if free_gb > 2 else C_YELLOW)

        search_lbl = f"Filtro: {self.search_query[:8]}" if self.search_query else "[Y] Buscar"
        nav_btns = [
            (305, 300, f"Canais: {short_src}", C_ACCENT_SOFT, C_ACCENT),
            (618, 235, "+ Adicionar Grupo", C_GREEN_DARK, C_GREEN),
            (866, 185, search_lbl, C_BADGE, C_BORDER),
            (1064, 188, "[X] Atualizar", C_BADGE, C_BORDER),
        ]
        nav_active = (self.state == "LIST" and self.focus_area == "NAV")
        for b_i, (bx, bw, btxt, bg_col, bd_col) in enumerate(nav_btns):
            focused = nav_active and (self.nav_idx == b_i)
            self.draw_rounded_rect(
                bx, 15, bw, 44, 11,
                C_ACCENT if focused else bg_col,
                border_color=C_TEXT if focused else bd_col,
                border_thickness=2 if focused else 1,
            )
            self.draw_text(btxt, bx + bw // 2, 26, self.font_sm, C_TEXT, max_w=bw - 16, align="center")

        # Sub-bar: Active source & hint
        self.draw_rect(0, 74, W, 38, (15, 19, 28, 255))
        self.draw_rect(0, 111, W, 1, C_BORDER)
        self.draw_rounded_rect(25, 88, 10, 10, 5, C_GREEN if src["kind"] == "telegram" else C_YELLOW)
        sub_txt = f"Fonte ativa: {src_label}   •   {n_ports} port(s)"
        if self.search_query:
            sub_txt += f"   •   Busca: '{self.search_query}'"
        self.draw_text(sub_txt, 44, 83, self.font_sm, C_TEXT, max_w=760)
        self.draw_text("Cima: Menu   •   [L1/R1] Pagina   •   [SELECT] Canais", W - 26, 83, self.font_sm, C_MUTED, align="right")

        if self.state == "LOADING":
            self.draw_rounded_rect(220, 260, 840, 170, 18, C_PANEL, border_color=C_ACCENT, border_thickness=2, shadow=True)
            self.draw_text("Carregando catalogo...", W // 2, 292, self.font_lg, C_TEXT, align="center")
            self.draw_text(self.status_msg, W // 2, 344, self.font_md, C_MUTED, align="center", max_w=780)

        elif self.state in ("LIST", "CONFIRM"):
            if not self.items:
                self.draw_rounded_rect(220, 250, 840, 190, 18, C_PANEL, border_color=C_BORDER, border_thickness=1, shadow=True)
                self.draw_text("Nenhum jogo encontrado com esse filtro", W // 2, 295, self.font_lg, C_TEXT, align="center")
                self.draw_text("Aperte [B] para limpar a busca ou use o menu acima.", W // 2, 345, self.font_md, C_MUTED, align="center")
            else:
                card_w, card_h = 394, 252
                gap_x, gap_y = 20, 18
                start_x, start_y = 29, 122
                end = min(len(self.items), self.scroll + self.visible_cards)
                for slot_i, i in enumerate(range(self.scroll, end)):
                    item = self.items[i]
                    col = slot_i % self.grid_cols
                    row = slot_i // self.grid_cols
                    cx = start_x + col * (card_w + gap_x)
                    cy = start_y + row * (card_h + gap_y)
                    selected = (self.focus_area == "GRID" and i == self.idx)

                    self.draw_rounded_rect(
                        cx, cy, card_w, card_h, 15,
                        C_CARD_SEL if selected else C_CARD,
                        border_color=C_ACCENT if selected else C_BORDER,
                        border_thickness=2 if selected else 1,
                        shadow=True,
                    )

                    if item.get("is_load_more"):
                        self.draw_rounded_rect(cx + 10, cy + 12, card_w - 20, 138, 12, C_ACCENT_SOFT, border_color=C_ACCENT, border_thickness=1)
                        self.draw_text("+ MAIS", cx + card_w // 2, cy + 56, self.font_lg, C_TEXT, align="center")
                        self.draw_text("Lote anterior do Telegram", cx + card_w // 2, cy + 96, self.font_sm, C_MUTED, align="center")
                        self.draw_text(item["title"], cx + 14, cy + 164, self.font_md, C_TEXT, max_w=card_w - 28)
                        btn_c = C_BADGE if self.loading_more else C_ACCENT
                        btn_t = "CARREGANDO..." if self.loading_more else "[A] CARREGAR"
                        self.draw_rounded_rect(cx + 14, cy + 208, card_w - 28, 32, 10, btn_c)
                        self.draw_text(btn_t, cx + card_w // 2, cy + 214, self.font_sm, C_TEXT, align="center")
                        continue

                    # Card Cover
                    cov_x, cov_y, cov_w, cov_h = cx + 10, cy + 10, card_w - 20, 140
                    self.draw_rounded_rect(cov_x, cov_y, cov_w, cov_h, 11, (12, 15, 22, 255))
                    tex = self.get_cover_texture(item)
                    if tex:
                        tw, th = tex.size
                        scale = min(cov_w / max(tw, 1), cov_h / max(th, 1))
                        dw, dh = int(tw * scale), int(th * scale)
                        dx = cov_x + (cov_w - dw) // 2
                        dy = cov_y + (cov_h - dh) // 2
                        self.renderer.copy(tex, dstrect=(dx, dy, dw, dh))
                    else:
                        self.draw_generic_cover(item, cov_x, cov_y, cov_w, cov_h, compact=True)

                    # Floating Format Badge & Installed/Update Pill on Cover
                    self.draw_rounded_rect(cov_x + 8, cov_y + 8, 66, 24, 12, (14, 17, 23, 220), border_color=C_BORDER, border_thickness=1)
                    self.draw_text(item["ext"], cov_x + 41, cov_y + 11, self.font_sm, C_TEXT, align="center")
                    if item.get("installed") and item.get("is_update"):
                        self.draw_rounded_rect(cov_x + cov_w - 92, cov_y + 8, 84, 24, 12, C_YELLOW)
                        self.draw_text("UPDATE", cov_x + cov_w - 50, cov_y + 11, self.font_sm, (12, 15, 22, 255), align="center")
                    elif item.get("installed"):
                        self.draw_rounded_rect(cov_x + cov_w - 84, cov_y + 8, 76, 24, 12, C_GREEN)
                        self.draw_text("NO SD", cov_x + cov_w - 46, cov_y + 11, self.font_sm, C_TEXT, align="center")
                    elif item.get("is_update"):
                        self.draw_rounded_rect(cov_x + cov_w - 92, cov_y + 8, 84, 24, 12, C_ACCENT)
                        self.draw_text("FIX/UPD", cov_x + cov_w - 50, cov_y + 11, self.font_sm, C_TEXT, align="center")

                    # Card Title (2 wrapped lines)
                    self.draw_text_wrapped(item["title"], cx + 14, cy + 158, self.font_md, C_TEXT, max_w=card_w - 28, max_lines=2, line_h=24)

                    # Bottom Metadata + Action Pill
                    sz_val = item.get("size", 0)
                    det_c = self.details_cache.get(item["id"])
                    sz_str = det_c["size_str"] if det_c else (format_size(sz_val) if sz_val > 0 else "Drive")
                    dt_str = det_c["date_str"] if det_c else item.get("date_str", "-")
                    self.draw_text(f"{sz_str}  •  {dt_str}", cx + 14, cy + 217, self.font_sm, C_YELLOW if sz_val > 0 or det_c else C_MUTED, max_w=240)

                    if item.get("installed") and item.get("is_update"):
                        self.draw_rounded_rect(cx + card_w - 116, cy + 212, 102, 28, 14, C_YELLOW)
                        self.draw_text("ATUALIZAR", cx + card_w - 65, cy + 217, self.font_sm, (12, 15, 22, 255), align="center")
                    elif item.get("installed"):
                        self.draw_rounded_rect(cx + card_w - 116, cy + 212, 102, 28, 14, C_GREEN_DARK, border_color=C_GREEN, border_thickness=1)
                        self.draw_text("INSTALADO", cx + card_w - 65, cy + 217, self.font_sm, C_GREEN, align="center")
                    else:
                        pill_bg = C_GREEN if selected else C_BADGE
                        pill_txt = "[A] BAIXAR" if selected else "ABRIR"
                        self.draw_rounded_rect(cx + card_w - 116, cy + 212, 102, 28, 14, pill_bg)
                        self.draw_text(pill_txt, cx + card_w - 65, cy + 217, self.font_sm, C_TEXT, align="center")

            if self.state == "CONFIRM" and self.items:
                cur = self.items[self.idx]
                det = self.get_item_details(cur)
                is_inst = cur.get("installed")
                self.draw_rounded_rect(100, 96, 1080, 540, 20, (16, 20, 29, 255), border_color=C_GREEN if is_inst else C_ACCENT, border_thickness=2, shadow=True)

                cov_box = (132, 130, 420, 240)
                self.draw_rounded_rect(*cov_box, 14, (12, 15, 22, 255), border_color=C_BORDER, border_thickness=1)
                tex = self.get_cover_texture(cur)
                if tex:
                    tw, th = tex.size
                    scale = min(416 / max(tw, 1), 236 / max(th, 1))
                    dw, dh = int(tw * scale), int(th * scale)
                    dx = 132 + (420 - dw) // 2
                    dy = 130 + (240 - dh) // 2
                    self.renderer.copy(tex, dstrect=(dx, dy, dw, dh))
                else:
                    self.draw_generic_cover(cur, *cov_box)

                self.draw_rounded_rect(132, 386, 420, 38, 12, C_BADGE)
                self.draw_text(f"Fonte: {src_label}", 342, 396, self.font_sm, C_YELLOW, max_w=400, align="center")

                self.draw_text_wrapped(cur["title"], 584, 130, self.font_lg, C_TEXT, max_w=560, max_lines=2, line_h=34)
                self.draw_text(f"Arquivo: {cur['name']}", 584, 212, self.font_sm, C_MUTED, max_w=560)
                if det:
                    self.draw_text(f"Tamanho Total: {det['size_str']}    •    Data: {det['date_str']}", 584, 248, self.font_md, C_YELLOW, max_w=560)
                    parts_preview = ", ".join(det["parts"][:3]) + ("..." if len(det["parts"]) > 3 else "")
                    self.draw_text(f"Partes ({len(det['parts'])}): {parts_preview}", 584, 286, self.font_sm, C_MUTED, max_w=560)
                else:
                    self.draw_text("Obtendo tamanho e detalhes...", 584, 248, self.font_md, C_MUTED, max_w=560)

                is_inst = cur.get("installed")
                is_upd = cur.get("is_update")
                cap_txt = (cur.get("caption") or "").replace("\n", " ").strip()
                if cap_txt:
                    self.draw_text_wrapped(cap_txt, 584, 316, self.font_sm, C_TEXT, max_w=560, max_lines=2, line_h=22)

                if is_inst and is_upd:
                    st_bg = (52, 42, 16, 255)
                    st_bd = C_YELLOW
                    st_txt = "Melhoria detectada! Atualiza por cima preservando seus saves."
                    st_col = C_YELLOW
                elif is_inst:
                    st_bg = C_GREEN_DARK
                    st_bd = C_GREEN
                    st_txt = "Ja instalado no SD ([X] para atualizar/reinstalar por cima)"
                    st_col = C_GREEN
                elif is_upd:
                    st_bg = C_ACCENT_SOFT
                    st_bd = C_ACCENT
                    st_txt = "Arquivo de melhoria/fix — sera instalado normalmente no SD"
                    st_col = C_TEXT
                else:
                    st_bg = C_ACCENT_SOFT
                    st_bd = C_ACCENT
                    st_txt = "Pronto para baixar e instalar no Trimui"
                    st_col = C_TEXT
                self.draw_rounded_rect(584, 374, 560, 44, 12, st_bg, border_color=st_bd, border_thickness=1)
                self.draw_text(st_txt, 602, 387, self.font_sm, st_col, max_w=524)

                if is_inst and is_upd:
                    self.draw_rounded_rect(584, 536, 330, 56, 14, C_YELLOW)
                    self.draw_text("[A] Atualizar Port", 749, 552, self.font_md, (12, 15, 22, 255), align="center")
                    self.draw_rounded_rect(934, 536, 210, 56, 14, C_BADGE)
                    self.draw_text("[B] Voltar", 1039, 552, self.font_md, C_TEXT, align="center")
                elif is_inst:
                    self.draw_rounded_rect(584, 536, 330, 56, 14, C_ACCENT)
                    self.draw_text("[X] Reinstalar / Atualizar", 749, 552, self.font_md, C_TEXT, align="center")
                    self.draw_rounded_rect(934, 536, 210, 56, 14, C_BADGE)
                    self.draw_text("[B] Voltar", 1039, 552, self.font_md, C_TEXT, align="center")
                else:
                    self.draw_rounded_rect(584, 536, 330, 56, 14, C_GREEN)
                    self.draw_text("[A] Baixar e Instalar", 749, 552, self.font_md, C_TEXT, align="center")
                    self.draw_rounded_rect(934, 536, 210, 56, 14, C_BADGE)
                    self.draw_text("[B] Voltar", 1039, 552, self.font_md, C_TEXT, align="center")

        elif self.state == "PROGRESS":
            self.draw_rounded_rect(200, 200, 880, 290, 20, C_PANEL, border_color=C_ACCENT, border_thickness=2, shadow=True)
            with self.lock:
                step = self.progress_step
                pct = self.progress_pct
                detail = self.progress_detail
            self.draw_text(step, W // 2, 232, self.font_lg, C_TEXT, align="center")
            self.draw_rounded_rect(260, 298, 760, 34, 17, (14, 17, 23, 255), border_color=C_BORDER, border_thickness=1)
            fill_w = int(756 * max(0.0, min(100.0, pct)) / 100.0)
            if fill_w > 4:
                self.draw_rounded_rect(262, 300, fill_w, 30, 15, C_GREEN)
            self.draw_text(detail, W // 2, 354, self.font_md, C_MUTED, align="center", max_w=820)
            self.draw_rounded_rect(490, 412, 300, 50, 14, C_BADGE, border_color=C_BORDER, border_thickness=1)
            self.draw_text("[B] Cancelar", W // 2, 425, self.font_md, C_TEXT, align="center")

        elif self.state == "DONE":
            self.draw_rounded_rect(220, 210, 840, 270, 20, C_PANEL, border_color=C_GREEN, border_thickness=2, shadow=True)
            self.draw_text("Instalacao Concluida!", W // 2, 248, self.font_lg, C_GREEN, align="center")
            self.draw_text(self.status_msg, W // 2, 306, self.font_md, C_TEXT, align="center", max_w=780)
            self.draw_text("Lista de PORTS atualizada automaticamente.", W // 2, 346, self.font_sm, C_MUTED, align="center")
            self.draw_rounded_rect(490, 402, 300, 52, 14, C_ACCENT)
            self.draw_text("[A] Voltar para Loja", W // 2, 416, self.font_md, C_TEXT, align="center")

        elif self.state == "ERROR":
            self.draw_rounded_rect(160, 195, 960, 300, 20, C_PANEL, border_color=C_RED, border_thickness=2, shadow=True)
            self.draw_text("Nao foi possivel carregar esta fonte", W // 2, 228, self.font_lg, C_RED, align="center")
            self.draw_text_wrapped(self.error_msg, 210, 282, self.font_sm, C_TEXT, max_w=860, max_lines=3, line_h=24)
            if "limite de download" in self.error_msg.lower() or "cota" in self.error_msg.lower():
                self.draw_text("Muitos downloads recentes. Aguarde ate 24h ou use o Telegram.", W // 2, 366, self.font_sm, C_YELLOW, align="center", max_w=860)
            self.draw_rounded_rect(220, 416, 300, 52, 14, C_ACCENT)
            self.draw_text("[A] Trocar Canal / Fonte", 370, 430, self.font_md, C_TEXT, align="center")
            self.draw_rounded_rect(545, 416, 260, 52, 14, C_GREEN_DARK, border_color=C_GREEN, border_thickness=1)
            self.draw_text("[X] Tentar de Novo", 675, 430, self.font_md, C_TEXT, align="center")
            self.draw_rounded_rect(830, 416, 230, 52, 14, C_BADGE)
            self.draw_text("[B] Voltar / Sair", 945, 430, self.font_md, C_TEXT, align="center")

        elif self.state == "SOURCES":
            self.draw_rounded_rect(140, 120, 1000, 520, 20, C_PANEL, border_color=C_ACCENT, border_thickness=2, shadow=True)
            self.draw_text("Canais e Fontes de Ports", W // 2, 144, self.font_lg, C_TEXT, align="center")
            self.draw_text("Escolha um canal/grupo do Telegram, seus Salvos ou o Google Drive", W // 2, 180, self.font_sm, C_MUTED, align="center")

            total_rows = len(self.sources) + 1
            max_vis = 6
            start_i = max(0, min(self.source_menu_idx - max_vis + 1, max(0, total_rows - max_vis)))
            end_i = min(total_rows, start_i + max_vis)
            for r_i, s_i in enumerate(range(start_i, end_i)):
                ry = 216 + r_i * 64
                sel = (s_i == self.source_menu_idx)
                is_add = (s_i == 0)
                bg = C_ACCENT if sel else (C_GREEN_DARK if is_add else C_CARD)
                self.draw_rounded_rect(
                    180, ry, 920, 54, 12, bg,
                    border_color=C_TEXT if sel else (C_GREEN if is_add else C_BORDER),
                    border_thickness=2 if sel else 1,
                )
                if is_add:
                    self.draw_text("+ Adicionar Novo Grupo ou Canal do Telegram (t.me / @canal)", 204, ry + 15, self.font_md, C_TEXT, max_w=870)
                else:
                    s_obj = self.sources[s_i - 1]
                    kind_tag = "DRIVE" if s_obj["kind"] == "drive" else ("SALVOS" if s_obj["chat"] == "me" else "CANAL")
                    tag_col = C_YELLOW if s_obj["kind"] == "drive" else C_ACCENT_SOFT
                    self.draw_rounded_rect(196, ry + 12, 86, 30, 10, tag_col)
                    self.draw_text(kind_tag, 239, ry + 18, self.font_sm, C_TEXT, align="center")
                    self.draw_text(s_obj["label"], 298, ry + 15, self.font_md, C_TEXT, max_w=490)
                    tags = []
                    if (s_i - 1) == self.source_idx:
                        tags.append("ATIVO")
                    if s_obj.get("removable"):
                        tags.append("[Y] Remover")
                    if tags:
                        self.draw_text("  •  ".join(tags), 1076, ry + 18, self.font_sm, C_GREEN if (s_i - 1) == self.source_idx else C_MUTED, align="right")

        elif self.state == "SEARCH":
            is_add_src = (self.kb_mode == "ADD_SOURCE")
            self.draw_rounded_rect(140, 118, 1000, 526, 20, C_PANEL, border_color=C_GREEN if is_add_src else C_ACCENT, border_thickness=2, shadow=True)
            kb_title = "Adicionar Grupo ou Canal do Telegram" if is_add_src else f"Buscar Port em {src_label}"
            self.draw_text(kb_title, W // 2, 136, self.font_lg, C_TEXT, align="center")

            self.draw_rounded_rect(180, 178, 920, 48, 12, (12, 15, 22, 255), border_color=C_BORDER, border_thickness=1)
            if is_add_src:
                q_disp = self.source_input if self.source_input else "Ex: @trimuiports ou t.me/trimuiports ou -100..."
                q_col = C_TEXT if self.source_input else C_MUTED
                self.draw_text(q_disp, 200, 190, self.font_md, q_col, max_w=880)
                if self.source_error:
                    self.draw_text(self.source_error, W // 2, 230, self.font_sm, C_RED, align="center", max_w=920)
            else:
                q_disp = self.search_query if self.search_query else "Digite o nome do jogo..."
                q_col = C_TEXT if self.search_query else C_MUTED
                self.draw_text(q_disp, 200, 190, self.font_md, q_col, max_w=700)
                self.draw_text(f"{len(self.items)} encontrado(s)", 1080, 193, self.font_sm, C_GREEN if self.items else C_RED, align="right")

            rows = self.kb_rows_source if is_add_src else self.kb_rows
            start_y = 252 if is_add_src else 264
            row_step = 70 if is_add_src else 74
            key_h = 56 if is_add_src else 60
            for r_i, row in enumerate(rows):
                n_cols = len(row)
                total_w = 920
                gap = 8
                key_w = (total_w - gap * (n_cols - 1)) // n_cols
                ky = start_y + r_i * row_step
                for c_i, key in enumerate(row):
                    kx = 180 + c_i * (key_w + gap)
                    sel = (r_i == self.kb_row and c_i == self.kb_col)
                    bg = C_ACCENT if sel else (C_GREEN if key == "OK" else C_BADGE)
                    self.draw_rounded_rect(kx, ky, key_w, key_h, 11, bg, border_color=C_TEXT if sel else None, border_thickness=2 if sel else 0)
                    self.draw_text(key, kx + key_w // 2, ky + (key_h - 22) // 2, self.font_sm if len(key) > 2 else self.font_md, C_TEXT, align="center")

        # Bottom Legend
        self.draw_rect(0, 662, W, 58, C_TOPBAR)
        self.draw_rect(0, 662, W, 1, C_BORDER)
        if self.state == "SOURCES":
            legend = "[Cima/Baixo] Navegar   [A] Abrir / Adicionar Canal   [Y] Remover   [B] Voltar"
        elif self.state == "SEARCH":
            legend = "[D-Pad] Mover Tecla    [A] Digitar / OK    [B / Y] Voltar"
        elif self.state == "CONFIRM":
            legend = "[A] Baixar e Instalar    [B] Voltar para Loja"
        elif self.state == "PROGRESS":
            legend = "[B] Cancelar operacao    [Power] Apagar Tela (Standby)"
        else:
            b_txt = "[B] Limpar Busca" if self.search_query else "[B] Sair"
            legend = f"[D-Pad] Loja & Menu Topo   [A] Abrir   [Y] Buscar   [X] Atualizar   [SELECT / L2] Canais   {b_txt}"
        self.draw_text(
            legend,
            W // 2,
            682,
            self.font_sm,
            C_MUTED,
            align="center",
        )

        self.renderer.present()

    def run(self):
        self.start_fetch_list()
        try:
            while self.running:
                for event in sdl2.ext.get_events():
                    if event.type == sdl2.SDL_QUIT:
                        self.running = False
                    elif event.type == sdl2.SDL_KEYDOWN:
                        sym = event.key.keysym.sym
                        if sym == sdl2.SDLK_ESCAPE:
                            self.handle_action("B")
                        elif sym == sdl2.SDLK_UP:
                            self.handle_action("UP")
                        elif sym == sdl2.SDLK_DOWN:
                            self.handle_action("DOWN")
                        elif sym == sdl2.SDLK_LEFT:
                            self.handle_action("LEFT")
                        elif sym == sdl2.SDLK_RIGHT:
                            self.handle_action("RIGHT")
                        elif sym == sdl2.SDLK_RETURN:
                            self.handle_action("A")

                for act in self.evdev.poll():
                    self.handle_action(act)

                if self.screen_off:
                    sdl2.SDL_Delay(100)
                else:
                    self.render()
                    sdl2.SDL_Delay(16)
        finally:
            self.set_screen_off(False)
            self.evdev.close()
            self.text_cache.clear()
            self.cover_cache.clear()
            self.font_lg = None
            self.font_md = None
            self.font_sm = None
            sdl2.ext.quit()


if __name__ == "__main__":
    app = AppGUI()
    app.run()
