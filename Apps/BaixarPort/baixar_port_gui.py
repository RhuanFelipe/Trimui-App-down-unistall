#!/usr/bin/env python3
import asyncio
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

# Colors (R, G, B, A)
C_BG = (14, 17, 23, 255)
C_PANEL = (24, 29, 39, 255)
C_BORDER = (48, 56, 72, 255)
C_TOPBAR = (20, 24, 33, 255)
C_ACCENT = (31, 111, 235, 255)
C_ACCENT_SOFT = (42, 74, 128, 255)
C_GREEN = (46, 160, 67, 255)
C_RED = (218, 54, 51, 255)
C_YELLOW = (210, 153, 34, 255)
C_TEXT = (240, 246, 252, 255)
C_MUTED = (139, 148, 158, 255)
C_BADGE = (40, 48, 64, 255)


def get_ssl_context():
    for ca_path in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/mnt/SDCARD/System/etc/ssl/certs/ca-certificates.crt",
    ):
        if os.path.isfile(ca_path):
            return ssl.create_default_context(cafile=ca_path)
    return ssl._create_unverified_context()


SSL_CTX = get_ssl_context()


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


def fetch_telegram_files():
    async def _run():
        asyncio.get_running_loop().time = time.time
        client = _create_telegram_client()
        await client.connect()
        print("[TG] Connected! Checking auth...", flush=True)
        try:
            if not await client.is_user_authorized():
                raise RuntimeError("Sessao Telegram expirada. Rode telegram_login.py no PC.")
            groups = {}
            async for msg in client.iter_messages("me", limit=200):
                if not msg.document or not msg.file:
                    continue
                name = msg.file.name or ""
                gkey, pnum, canon_name, ext_badge = split_multipart_name(name)
                if not gkey:
                    continue
                sz = msg.file.size or 0
                dt_str = msg.date.strftime("%d/%m/%Y") if msg.date else "-"
                part_entry = {
                    "tg_msg_id": msg.id,
                    "name": name,
                    "size": sz,
                    "part_num": pnum,
                    "date_str": dt_str,
                }
                if gkey not in groups:
                    groups[gkey] = {
                        "canon_name": canon_name,
                        "ext": ext_badge,
                        "parts": [],
                    }
                groups[gkey]["parts"].append(part_entry)

            items = []
            for gkey, grp in groups.items():
                parts = grp["parts"]
                parts.sort(key=lambda p: (p["part_num"], p["name"].lower()))
                total_sz = sum(p["size"] for p in parts)
                first = parts[0]
                is_multi = len(parts) > 1
                badge = f"{len(parts)} PTS" if is_multi else grp["ext"]
                items.append({
                    "id": f"tg_{first['tg_msg_id']}",
                    "tg_msg_id": first["tg_msg_id"],
                    "source": "telegram",
                    "name": grp["canon_name"] if is_multi else first["name"],
                    "title": clean_display_title(grp["canon_name"]),
                    "ext": badge,
                    "is_folder": False,
                    "parts": parts,
                    "size": total_sz,
                    "date_str": first["date_str"],
                })
            return items
        finally:
            await client.disconnect()

    items = asyncio.run(_run())
    items.sort(key=lambda x: x["title"].lower())
    return items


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
                        28: "A", 57: "A", 305: "A", 315: "A",
                        1: "B", 14: "B", 304: "B", 314: "B", 316: "B",
                        307: "Y",
                        308: "X",
                        310: "L1",
                        311: "R1",
                        312: "L2",
                        313: "R2",
                    }.get(code)
                elif ev_type == 3:
                    if code == 17:
                        act = "UP" if value < 0 else ("DOWN" if value > 0 else None)
                    elif code == 16:
                        act = "LEFT" if value < 0 else ("RIGHT" if value > 0 else None)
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


def find_sd_payload_root(extract_dir):
    def has_sd_tree(d):
        return any(find_ci_child(d, f) for f in ("roms", "data", "imgs"))

    def has_sh(d):
        return any(f.lower().endswith(".sh") and os.path.isfile(os.path.join(d, f)) for f in os.listdir(d))

    if has_sd_tree(extract_dir) or has_sh(extract_dir):
        return ("unified", extract_dir)

    entries = [
        os.path.join(extract_dir, e)
        for e in os.listdir(extract_dir)
        if e != "__MACOSX" and os.path.isdir(os.path.join(extract_dir, e))
    ]
    if len(entries) == 1:
        sub = entries[0]
        if has_sd_tree(sub) or has_sh(sub):
            return ("unified", sub)

    return (None, None)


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

    return total_items, installed_sh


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

    def _download_telegram_file(self, msg_id, dest_path):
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
                msg = await client.get_messages("me", ids=msg_id)
                if not msg or not msg.document:
                    raise RuntimeError("Arquivo nao encontrado nas Mensagens Salvas.")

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
                            msg_data=("me", msg_id),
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
        src_name = "Telegram Salvos" if item.get("source") == "telegram" else "Google Drive"
        self._emit(step=f"1/3 Baixando do {src_name}...", pct=0.0, detail=name)

        shutil.rmtree(TMP_ROOT, ignore_errors=True)
        os.makedirs(TMP_ROOT, exist_ok=True)
        extract_dir = os.path.join(TMP_ROOT, "extracted")
        os.makedirs(extract_dir, exist_ok=True)

        if item.get("source") == "telegram":
            parts = item.get("parts") or [{"tg_msg_id": item["tg_msg_id"], "name": name}]
            if len(parts) > 1:
                downloaded_paths = []
                total_f = len(parts)
                for i, pentry in enumerate(parts, 1):
                    if self.cancel_ev.is_set():
                        raise DownloadCancelled()
                    self._emit(step=f"1/3 Baixando parte {i}/{total_f}...", pct=0.0, detail=pentry["name"])
                    dest = os.path.join(TMP_ROOT, pentry["name"])
                    self._download_telegram_file(pentry["tg_msg_id"], dest)
                    downloaded_paths.append(dest)
                part1 = [p for p in downloaded_paths if re.search(r"\.(part0*1\.rar|001)$", p, re.I)]
                if not part1:
                    part1 = [p for p in downloaded_paths if re.search(r"\.(zip|rar|7z)$", p, re.I)]
                to_extract = part1[:1] if part1 else downloaded_paths[:1]
            else:
                archive_path = os.path.join(TMP_ROOT, parts[0]["name"])
                self._download_telegram_file(parts[0]["tg_msg_id"], archive_path)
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

        self._emit(step="3/3 Organizando pastas no cartao SD...", pct=95.0, detail="Movendo para Roms/PORTS, Data/ports e Imgs/PORTS")
        layout, payload_root = find_sd_payload_root(extract_dir)
        if not payload_root:
            raise RuntimeError("Estrutura nao reconhecida (esperado Roms/Data/Imgs ou .sh).")

        total_items, installed_sh = install_extracted_payload(layout, payload_root)
        if total_items == 0:
            raise RuntimeError("Nenhum arquivo valido de port encontrado.")

        try:
            os.sync()
        except Exception:
            pass
        print(f"[INSTALL] layout={layout} root={payload_root} items={total_items} sh={installed_sh}", flush=True)
        shutil.rmtree(TMP_ROOT, ignore_errors=True)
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
        sdl2.ext.renderer.set_texture_scale_quality("linear")
        self.window.show()

        self.font_lg = sdl2.ext.FontTTF(FONT_PATH, 28, (255, 255, 255, 255))
        self.font_md = sdl2.ext.FontTTF(FONT_PATH, 22, (255, 255, 255, 255))
        self.font_sm = sdl2.ext.FontTTF(FONT_PATH, 17, (255, 255, 255, 255))
        self.text_cache = {}
        self.cover_cache = {}
        self.cover_pending = {}
        self.details_cache = {}
        self.details_pending = set()

        self.evdev = EvdevInput()
        self.all_items = []
        self.items = []
        self.idx = 0
        self.scroll = 0
        self.visible_rows = 10

        self.search_query = ""
        self.kb_row = 0
        self.kb_col = 0
        self.kb_rows = [
            list("ABCDEFGHIJ"),
            list("KLMNOPQRST"),
            list("UVWXYZ0123"),
            list("456789") + ["ESPACO", "APAGAR", "LIMPAR", "OK"],
        ]

        self.state = "LOADING"  # LOADING, LIST, CONFIRM, SEARCH, PROGRESS, DONE, ERROR
        self.source = "telegram" if has_telegram_session() else "drive"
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

    def draw_text(self, text, x, y, font, color=C_TEXT, max_w=None, align="left"):
        if not text:
            return
        key = (id(font), text)
        tex = self.text_cache.get(key)
        if tex is None:
            if len(self.text_cache) > 400:
                self.text_cache.clear()
            surf = font.render_text(text)
            tex = sdl2.ext.renderer.Texture(self.renderer, surf)
            self.text_cache[key] = tex
        sdl2.SDL_SetTextureColorMod(tex.tx, color[0], color[1], color[2])
        tw, th = tex.size
        if max_w and tw > max_w:
            tw = max_w
        dx = x
        if align == "right":
            dx = x - tw
        elif align == "center":
            dx = x - tw // 2
        self.renderer.copy(tex, srcrect=(0, 0, tw, th), dstrect=(dx, y, tw, th))

    def get_cover_texture(self, item):
        fid = item["id"]
        with self.lock:
            if fid in self.cover_cache:
                return self.cover_cache[fid]
        path = os.path.join(COVERS_DIR, f"{fid}.jpg")
        if os.path.isfile(path) and os.path.getsize(path) > 500:
            try:
                surf = sdl2.ext.image.load_img(path)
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
        res = fetch_cover_for_item(item)
        with self.lock:
            self.cover_pending.pop(fid, None)
            if not res:
                self.cover_cache[fid] = None

    def draw_generic_cover(self, item, x, y, w, h):
        self.draw_rect(x + 12, y + 12, w - 24, h - 24, (22, 28, 40, 255))
        self.draw_rect(x + 12, y + 12, w - 24, h - 24, (56, 68, 90, 255), fill=False)
        cx = x + w // 2
        badge = item.get("ext") or "PORT"
        self.draw_rect(cx - 44, y + 62, 88, 32, C_ACCENT_SOFT)
        self.draw_rect(cx - 44, y + 62, 88, 32, C_ACCENT, fill=False)
        self.draw_text(badge, cx, y + 68, self.font_sm, C_TEXT, align="center")
        self.draw_text(item["title"], cx, y + 122, self.font_lg, C_TEXT, max_w=w - 64, align="center")
        self.draw_text("Capa generica  •  Port Trimui", cx, y + 172, self.font_sm, C_MUTED, max_w=w - 64, align="center")

    def get_item_details(self, item):
        fid = item["id"]
        if fid in self.details_cache:
            return self.details_cache[fid]
        if fid not in self.details_pending:
            self.details_pending.add(fid)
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
        base = re.sub(r"[^a-z0-9]", "", item["title"].lower())
        roms_dir = os.path.join(SD_ROOT, "Roms", "PORTS")
        if os.path.isdir(roms_dir) and len(base) >= 4:
            for f in os.listdir(roms_dir):
                if f.lower().endswith(".sh"):
                    stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(f)[0].lower())
                    if len(stem) >= 4 and (base in stem or stem in base):
                        return True
        return False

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

    def start_fetch_list(self):
        self.state = "LOADING"
        src_name = "Telegram Salvos" if self.source == "telegram" else "Google Drive"
        self.status_msg = f"Buscando lista de ports no {src_name}..."
        threading.Thread(target=self._bg_fetch_list, daemon=True).start()

    def _bg_fetch_list(self):
        try:
            if self.source == "telegram":
                items = fetch_telegram_files()
            else:
                items = fetch_drive_files()
            with self.lock:
                self.all_items = items
                self.refresh_installed_flags()
                self.apply_search_filter()
                if self.all_items:
                    self.state = "LIST"
                else:
                    self.state = "ERROR"
                    if self.source == "telegram":
                        self.error_msg = "Nenhum arquivo .rar, .zip ou .7z nas Mensagens Salvas."
                    else:
                        self.error_msg = "Nenhum arquivo .rar, .zip ou .7z encontrado na pasta."
        except Exception as e:
            with self.lock:
                self.state = "ERROR"
                src_name = "Telegram" if self.source == "telegram" else "Drive"
                self.error_msg = f"Falha ao conectar no {src_name}: {e}"

    def start_install(self, item):
        with self.lock:
            self.install_seq += 1
            my_seq = self.install_seq
            self.cancel_event = threading.Event()
            cancel_ev = self.cancel_event
            self.state = "PROGRESS"
            src_name = "Telegram Salvos" if item.get("source") == "telegram" else "Google Drive"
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

    def apply_search_filter(self):
        q = self.search_query.strip().lower()
        if not q:
            self.items = list(self.all_items)
        else:
            self.items = [
                it for it in self.all_items
                if q in it["title"].lower() or q in it["name"].lower()
            ]
        self.idx = 0
        self.scroll = 0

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
                self.kb_row = 0
                self.kb_col = 0
                self.state = "SEARCH"
                return
            if act in ("L2", "R2"):
                self.source = "drive" if self.source == "telegram" else "telegram"
                self.search_query = ""
                self.start_fetch_list()
                return
            total = len(self.items)
            if total == 0:
                if act == "B":
                    if self.search_query:
                        self.search_query = ""
                        self.apply_search_filter()
                    else:
                        self.running = False
                return
            if act == "UP":
                self.idx = (self.idx - 1) % total
            elif act == "DOWN":
                self.idx = (self.idx + 1) % total
            elif act in ("L1", "LEFT"):
                self.idx = max(0, self.idx - self.visible_rows)
            elif act in ("R1", "RIGHT"):
                self.idx = min(total - 1, self.idx + self.visible_rows)
            elif act == "A":
                self.state = "CONFIRM"
            elif act == "X":
                self.start_fetch_list()
            elif act == "B":
                if self.search_query:
                    self.search_query = ""
                    self.apply_search_filter()
                else:
                    self.running = False

            if self.idx < self.scroll:
                self.scroll = self.idx
            elif self.idx >= self.scroll + self.visible_rows:
                self.scroll = self.idx - self.visible_rows + 1

        elif self.state == "SEARCH":
            if act == "UP":
                self.kb_row = (self.kb_row - 1) % len(self.kb_rows)
                self.kb_col = min(self.kb_col, len(self.kb_rows[self.kb_row]) - 1)
            elif act == "DOWN":
                self.kb_row = (self.kb_row + 1) % len(self.kb_rows)
                self.kb_col = min(self.kb_col, len(self.kb_rows[self.kb_row]) - 1)
            elif act == "LEFT":
                self.kb_col = (self.kb_col - 1) % len(self.kb_rows[self.kb_row])
            elif act == "RIGHT":
                self.kb_col = (self.kb_col + 1) % len(self.kb_rows[self.kb_row])
            elif act == "A":
                key = self.kb_rows[self.kb_row][self.kb_col]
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
                self.apply_search_filter()
                self.state = "LIST"

        elif self.state == "CONFIRM":
            cur = self.items[self.idx]
            if act == "A" and not cur.get("installed"):
                self.start_install(cur)
            elif act in ("B", "A"):
                self.state = "LIST"

        elif self.state == "PROGRESS":
            if act == "B":
                self.cancel_install()

        elif self.state in ("DONE", "ERROR"):
            if act in ("L2", "R2"):
                self.source = "drive" if self.source == "telegram" else "telegram"
                self.search_query = ""
                self.start_fetch_list()
                return
            if act in ("A", "B"):
                if self.items:
                    self.state = "LIST"
                else:
                    self.running = False

        elif self.state == "LOADING":
            if act == "B":
                self.running = False

    def render(self):
        self.renderer.clear(C_BG)

        # Top Bar
        self.draw_rect(0, 0, W, 64, C_TOPBAR)
        self.draw_rect(0, 63, W, 1, C_BORDER)
        self.draw_text("Baixar Port", 32, 16, self.font_lg, C_TEXT)
        src_label = "Telegram Salvos" if self.source == "telegram" else "Google Drive"
        sub = f"Por Rhuan Felipe  •  {len(self.items)} ports ({src_label})" if self.items else f"Por Rhuan Felipe  •  {src_label}"
        self.draw_text(sub, 215, 22, self.font_sm, C_MUTED)
        free_gb = get_free_sd_gb()
        self.draw_text(f"SD Livre: {free_gb:.1f} GB", W - 32, 20, self.font_md, C_GREEN if free_gb > 2 else C_YELLOW, align="right")

        if self.state == "LOADING":
            self.draw_rect(240, 280, 800, 140, C_PANEL)
            self.draw_rect(240, 280, 800, 140, C_BORDER, fill=False)
            self.draw_text(self.status_msg, W // 2, 335, self.font_md, C_TEXT, align="center")

        elif self.state in ("LIST", "CONFIRM"):
            # Left panel: Game list
            self.draw_rect(32, 84, 650, 560, C_PANEL)
            self.draw_rect(32, 84, 650, 560, C_BORDER, fill=False)

            row_h = 52
            end = min(len(self.items), self.scroll + self.visible_rows)
            for row_i, i in enumerate(range(self.scroll, end)):
                item = self.items[i]
                ry = 96 + row_i * row_h
                selected = (i == self.idx)
                if selected:
                    self.draw_rect(44, ry, 626, row_h - 4, C_ACCENT)
                self.draw_text(item["title"], 60, ry + 11, self.font_md, C_TEXT, max_w=475)
                if item.get("installed"):
                    self.draw_rect(546, ry + 10, 44, 28, C_GREEN)
                    self.draw_text("SD", 568, ry + 14, self.font_sm, C_TEXT, align="center")
                badge_col = C_ACCENT_SOFT if selected else C_BADGE
                self.draw_rect(600, ry + 10, 56, 28, badge_col)
                self.draw_text(item["ext"], 628, ry + 14, self.font_sm, C_TEXT, align="center")

            # Right panel: Cover + Details
            self.draw_rect(704, 84, 544, 560, C_PANEL)
            self.draw_rect(704, 84, 544, 560, C_BORDER, fill=False)

            if self.items:
                cur = self.items[self.idx]
                cover_box = (728, 108, 496, 280)
                self.draw_rect(*cover_box, (14, 17, 23, 255))
                self.draw_rect(*cover_box, C_BORDER, fill=False)
                tex = self.get_cover_texture(cur)
                if tex:
                    tw, th = tex.size
                    scale = min(492 / max(tw, 1), 276 / max(th, 1))
                    dw, dh = int(tw * scale), int(th * scale)
                    dx = 728 + (496 - dw) // 2
                    dy = 108 + (280 - dh) // 2
                    self.renderer.copy(tex, dstrect=(dx, dy, dw, dh))
                else:
                    self.draw_generic_cover(cur, *cover_box)

                self.draw_text(cur["title"], 728, 404, self.font_lg, C_TEXT, max_w=496)
                self.draw_text(f"Arquivo: {cur['name']}", 728, 444, self.font_sm, C_MUTED, max_w=496)
                det = self.get_item_details(cur)
                if det:
                    part_info = f"{len(det['parts'])} parte(s)" if (cur.get("is_folder") or len(det["parts"]) > 1) else cur["ext"]
                    self.draw_text(f"Tamanho: {det['size_str']}   •   {part_info}", 728, 472, self.font_sm, C_YELLOW, max_w=496)
                    st_txt = "Ja instalado no SD" if det["installed"] else "Nao instalado no SD"
                    st_col = C_GREEN if det["installed"] else C_MUTED
                    self.draw_text(f"Data: {det['date_str']}   •   {st_txt}", 728, 500, self.font_sm, st_col, max_w=496)
                else:
                    self.draw_text("Carregando tamanho e data...", 728, 476, self.font_sm, C_MUTED, max_w=496)

                if cur.get("installed"):
                    self.draw_rect(728, 550, 496, 62, C_BADGE)
                    self.draw_rect(728, 550, 496, 62, C_GREEN, fill=False)
                    self.draw_text("Ja no SD  •  [A] Ver Informacoes", 976, 568, self.font_md, C_GREEN, align="center")
                else:
                    self.draw_rect(728, 550, 496, 62, C_ACCENT)
                    self.draw_text("Aperte [A] para Detalhes / Instalar", 976, 568, self.font_md, C_TEXT, align="center")

            if self.state == "CONFIRM":
                self.draw_rect(190, 150, 900, 410, (18, 22, 30, 255))
                self.draw_rect(190, 150, 900, 410, C_GREEN if cur.get("installed") else C_ACCENT, fill=False)
                cur = self.items[self.idx]
                det = self.get_item_details(cur)
                is_inst = cur.get("installed")
                self.draw_text("Informacoes do Port" if is_inst else "Detalhes do Port", W // 2, 176, self.font_lg, C_TEXT, align="center")
                self.draw_text(cur["title"], W // 2, 224, self.font_md, C_YELLOW, align="center", max_w=840)
                self.draw_text(f"Origem: {cur['name']}", 230, 272, self.font_sm, C_MUTED, max_w=820)
                if det:
                    self.draw_text(f"Tamanho Total: {det['size_str']}    |    Data: {det['date_str']}", 230, 304, self.font_sm, C_TEXT, max_w=820)
                    st_txt = "Ja instalado no SD (download bloqueado)" if is_inst else "Ainda nao instalado"
                    self.draw_text(f"Status no Trimui: {st_txt}", 230, 336, self.font_sm, C_GREEN if is_inst else C_MUTED, max_w=820)
                    parts_preview = ", ".join(det["parts"][:3]) + ("..." if len(det["parts"]) > 3 else "")
                    self.draw_text(f"Arquivos: {parts_preview}", 230, 368, self.font_sm, C_MUTED, max_w=820)
                else:
                    self.draw_text("Obtendo tamanho e data no Google Drive...", 230, 304, self.font_sm, C_MUTED, max_w=820)
                if is_inst:
                    self.draw_rect(480, 468, 320, 56, C_BADGE)
                    self.draw_text("[B] Voltar", W // 2, 483, self.font_md, C_TEXT, align="center")
                else:
                    self.draw_rect(290, 468, 320, 56, C_GREEN)
                    self.draw_text("[A] Baixar e Instalar", 450, 483, self.font_md, C_TEXT, align="center")
                    self.draw_rect(670, 468, 320, 56, C_BADGE)
                    self.draw_text("[B] Voltar", 830, 483, self.font_md, C_TEXT, align="center")

        elif self.state == "PROGRESS":
            self.draw_rect(200, 200, 880, 290, C_PANEL)
            self.draw_rect(200, 200, 880, 290, C_BORDER, fill=False)
            with self.lock:
                step = self.progress_step
                pct = self.progress_pct
                detail = self.progress_detail
            self.draw_text(step, W // 2, 232, self.font_lg, C_TEXT, align="center")
            self.draw_rect(260, 298, 760, 34, (14, 17, 23, 255))
            self.draw_rect(260, 298, 760, 34, C_BORDER, fill=False)
            fill_w = int(756 * max(0.0, min(100.0, pct)) / 100.0)
            if fill_w > 0:
                self.draw_rect(262, 300, fill_w, 30, C_GREEN)
            self.draw_text(detail, W // 2, 354, self.font_md, C_MUTED, align="center", max_w=820)
            self.draw_rect(490, 412, 300, 50, C_BADGE)
            self.draw_rect(490, 412, 300, 50, C_BORDER, fill=False)
            self.draw_text("[B] Cancelar", W // 2, 425, self.font_md, C_TEXT, align="center")

        elif self.state == "DONE":
            self.draw_rect(220, 220, 840, 250, C_PANEL)
            self.draw_rect(220, 220, 840, 250, C_GREEN, fill=False)
            self.draw_text("Instalacao Concluida!", W // 2, 255, self.font_lg, C_GREEN, align="center")
            self.draw_text(self.status_msg, W // 2, 310, self.font_md, C_TEXT, align="center", max_w=780)
            self.draw_text("Lista de PORTS atualizada automaticamente.", W // 2, 348, self.font_sm, C_MUTED, align="center")
            self.draw_rect(490, 395, 300, 50, C_ACCENT)
            self.draw_text("[A] Voltar para Lista", W // 2, 408, self.font_md, C_TEXT, align="center")

        elif self.state == "ERROR":
            self.draw_rect(180, 220, 920, 250, C_PANEL)
            self.draw_rect(180, 220, 920, 250, C_RED, fill=False)
            self.draw_text("Ocorreu um Erro", W // 2, 255, self.font_lg, C_RED, align="center")
            self.draw_text(self.error_msg, W // 2, 310, self.font_sm, C_TEXT, align="center", max_w=860)
            if "limite de download" in self.error_msg.lower() or "cota" in self.error_msg.lower():
                self.draw_text("Muitos downloads recentes. Aguarde ate 24h e tente novamente.", W // 2, 345, self.font_sm, C_YELLOW, align="center", max_w=860)
            self.draw_rect(490, 395, 300, 50, C_BADGE)
            self.draw_text("[A] Voltar", W // 2, 408, self.font_md, C_TEXT, align="center")

        elif self.state == "SEARCH":
            # Show filtered preview behind/top and keyboard card
            self.draw_rect(140, 100, 1000, 520, C_PANEL)
            self.draw_rect(140, 100, 1000, 520, C_ACCENT, fill=False)
            self.draw_text("Buscar Port no Google Drive", W // 2, 122, self.font_lg, C_TEXT, align="center")

            # Search input box
            self.draw_rect(180, 175, 920, 52, (14, 17, 23, 255))
            self.draw_rect(180, 175, 920, 52, C_BORDER, fill=False)
            q_disp = self.search_query if self.search_query else "Digite o nome do jogo..."
            q_col = C_TEXT if self.search_query else C_MUTED
            self.draw_text(q_disp, 200, 189, self.font_md, q_col, max_w=700)
            self.draw_text(f"{len(self.items)} encontrado(s)", 1080, 192, self.font_sm, C_GREEN if self.items else C_RED, align="right")

            # Keyboard grid
            start_y = 252
            for r_i, row in enumerate(self.kb_rows):
                n_cols = len(row)
                total_w = 920
                gap = 8
                key_w = (total_w - gap * (n_cols - 1)) // n_cols
                ky = start_y + r_i * 76
                for c_i, key in enumerate(row):
                    kx = 180 + c_i * (key_w + gap)
                    sel = (r_i == self.kb_row and c_i == self.kb_col)
                    bg = C_ACCENT if sel else (C_GREEN if key == "OK" else C_BADGE)
                    self.draw_rect(kx, ky, key_w, 62, bg)
                    if sel:
                        self.draw_rect(kx, ky, key_w, 62, C_TEXT, fill=False)
                    self.draw_text(key, kx + key_w // 2, ky + 19, self.font_sm if len(key) > 2 else self.font_md, C_TEXT, align="center")

        # Bottom Legend
        self.draw_rect(0, 662, W, 58, C_TOPBAR)
        self.draw_rect(0, 662, W, 1, C_BORDER)
        if self.state == "SEARCH":
            legend = "[D-Pad] Mover Tecla    [A] Digitar / OK    [B / Y] Voltar para Lista"
        elif self.state == "PROGRESS":
            legend = "[B] Cancelar operacao    [Power] Apagar Tela (Standby)"
        else:
            b_txt = "[B] Limpar Busca" if self.search_query else "[B] Sair"
            legend = f"[Cima/Baixo] Navegar   [A] Instalar   [Y] Buscar   [X] Atualizar   [L2] Fonte   {b_txt}"
        self.draw_text(
            legend,
            W // 2,
            680,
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
            sdl2.ext.quit()


if __name__ == "__main__":
    app = AppGUI()
    app.run()
