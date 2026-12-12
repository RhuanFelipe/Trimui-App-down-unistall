#!/usr/bin/env python3
import glob
import html
import json
import os
import re
import select
import shutil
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
    return s[:1].upper() + s[1:] if s else filename


def file_ext_badge(filename):
    m = re.search(r"\.(rar|zip|7z)$", filename, flags=re.I)
    return m.group(1).upper() if m else "ARC"


def decode_drive_name(raw_name):
    s = raw_name.replace("\\x27", "'").replace("\\x22", '"').replace("\\x26", "&")
    s = s.replace("\\u0027", "'").replace("\\u0026", "&")
    return html.unescape(s)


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


def fetch_cover_for_item(item):
    os.makedirs(COVERS_DIR, exist_ok=True)
    out_path = os.path.join(COVERS_DIR, f"{item['id']}.jpg")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 500:
        return out_path

    q = item["title"]
    # 1. Try Steam Store Search
    try:
        api = "https://store.steampowered.com/api/storesearch/?term=" + urllib.parse.quote(q) + "&l=english&cc=US"
        req = urllib.request.Request(api, headers={"User-Agent": USER_AGENT})
        data = json.loads(urllib.request.urlopen(req, timeout=8, context=SSL_CTX).read().decode("utf-8", "ignore"))
        s_items = data.get("items") or []
        if s_items:
            appid = s_items[0].get("id")
            img_url = f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg"
            try:
                img_bytes = urllib.request.urlopen(urllib.request.Request(img_url, headers={"User-Agent": USER_AGENT}), timeout=8, context=SSL_CTX).read()
            except Exception:
                img_url = s_items[0].get("tiny_image")
                img_bytes = urllib.request.urlopen(urllib.request.Request(img_url, headers={"User-Agent": USER_AGENT}), timeout=8, context=SSL_CTX).read()
            if img_bytes:
                with open(out_path, "wb") as f:
                    f.write(img_bytes)
                return out_path
    except Exception:
        pass

    # 2. Fallback: Wikipedia REST API
    try:
        w_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(q.replace(" ", "_"))
        req = urllib.request.Request(w_url, headers={"User-Agent": "BaixarPort/1.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=8, context=SSL_CTX).read().decode("utf-8", "ignore"))
        thumb = (data.get("thumbnail") or {}).get("source")
        if thumb:
            img_bytes = urllib.request.urlopen(urllib.request.Request(thumb, headers={"User-Agent": "BaixarPort/1.0"}), timeout=8, context=SSL_CTX).read()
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
        self.last_repeat_t = {}
        for path in sorted(glob.glob("/dev/input/event*")):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                self.fds.append(fd)
            except Exception:
                pass

    def close(self):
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
                        307: "X",
                        308: "Y",
                        310: "L1",
                        311: "R1",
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
    for folder in ("roms", "data", "imgs"):
        if find_ci_child(extract_dir, folder):
            return ("sd_tree", extract_dir)

    entries = [
        os.path.join(extract_dir, e)
        for e in os.listdir(extract_dir)
        if os.path.isdir(os.path.join(extract_dir, e))
    ]
    if len(entries) == 1:
        sub = entries[0]
        for folder in ("roms", "data", "imgs"):
            if find_ci_child(sub, folder):
                return ("sd_tree", sub)

    def has_sh(d):
        return any(f.lower().endswith(".sh") and os.path.isfile(os.path.join(d, f)) for f in os.listdir(d))

    if has_sh(extract_dir):
        return ("portmaster", extract_dir)
    if len(entries) == 1 and has_sh(entries[0]):
        return ("portmaster", entries[0])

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

    if layout == "sd_tree":
        roms_dir = find_ci_child(payload_root, "roms")
        if roms_dir:
            ports_rom_dir = find_ci_child(roms_dir, "ports")
            if ports_rom_dir:
                dst = os.path.join(SD_ROOT, "Roms", "PORTS")
                total_items += move_merge_tree(ports_rom_dir, dst)
                for fname in os.listdir(dst):
                    if fname.lower().endswith(".sh"):
                        try:
                            os.chmod(os.path.join(dst, fname), 0o755)
                        except Exception:
                            pass
                installed_sh = [f for f in os.listdir(dst) if f.lower().endswith(".sh")][:3]

        data_dir = find_ci_child(payload_root, "data")
        if data_dir:
            ports_data_dir = find_ci_child(data_dir, "ports")
            if ports_data_dir:
                total_items += move_merge_tree(ports_data_dir, os.path.join(SD_ROOT, "Data", "ports"))

        imgs_dir = find_ci_child(payload_root, "imgs")
        if imgs_dir:
            ports_imgs_dir = find_ci_child(imgs_dir, "ports")
            if ports_imgs_dir:
                total_items += move_merge_tree(ports_imgs_dir, os.path.join(SD_ROOT, "Imgs", "PORTS"))

    elif layout == "portmaster":
        roms_dst = os.path.join(SD_ROOT, "Roms", "PORTS")
        data_dst = os.path.join(SD_ROOT, "Data", "ports")
        imgs_dst = os.path.join(SD_ROOT, "Imgs", "PORTS")
        os.makedirs(roms_dst, exist_ok=True)
        os.makedirs(data_dst, exist_ok=True)
        os.makedirs(imgs_dst, exist_ok=True)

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
            elif os.path.isdir(src_p):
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
        self.cover_pending = set()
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
        self.status_msg = "Conectando ao Google Drive..."
        self.error_msg = ""
        self.progress_step = ""
        self.progress_pct = 0.0
        self.progress_detail = ""
        self.lock = threading.Lock()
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
        if fid in self.cover_cache:
            return self.cover_cache[fid]
        path = os.path.join(COVERS_DIR, f"{fid}.jpg")
        if os.path.isfile(path) and os.path.getsize(path) > 500:
            try:
                surf = sdl2.ext.image.load_img(path)
                tex = sdl2.ext.renderer.Texture(self.renderer, surf)
                self.cover_cache[fid] = tex
                return tex
            except Exception:
                self.cover_cache[fid] = None
                return None
        if fid not in self.cover_pending:
            self.cover_pending.add(fid)
            threading.Thread(target=self._bg_fetch_cover, args=(item,), daemon=True).start()
        return None

    def _bg_fetch_cover(self, item):
        fetch_cover_for_item(item)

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
        self.status_msg = "Buscando lista de ports no Google Drive..."
        threading.Thread(target=self._bg_fetch_list, daemon=True).start()

    def _bg_fetch_list(self):
        try:
            items = fetch_drive_files()
            with self.lock:
                self.all_items = items
                self.refresh_installed_flags()
                self.apply_search_filter()
                if self.all_items:
                    self.state = "LIST"
                else:
                    self.state = "ERROR"
                    self.error_msg = "Nenhum arquivo .rar, .zip ou .7z encontrado na pasta."
        except Exception as e:
            with self.lock:
                self.state = "ERROR"
                self.error_msg = f"Falha ao conectar no Drive: {e}"

    def start_install(self, item):
        self.state = "PROGRESS"
        self.progress_step = "1/3 Baixando do Google Drive..."
        self.progress_pct = 0.0
        self.progress_detail = item["name"]
        threading.Thread(target=self._bg_install, args=(item,), daemon=True).start()

    def _download_single(self, fid, dest_path):
        url = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=45, context=SSL_CTX) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in ctype:
                body = resp.read().decode("utf-8", "ignore")
                m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', body)
                m_conf = re.search(r'name="confirm"\s+value="([^"]+)"', body)
                if not m_uuid:
                    raise RuntimeError("Google Drive retornou HTML em vez do arquivo.")
                conf = m_conf.group(1) if m_conf else "t"
                url2 = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm={conf}&uuid={m_uuid.group(1)}"
                resp2 = urllib.request.urlopen(urllib.request.Request(url2, headers={"User-Agent": USER_AGENT}), timeout=45, context=SSL_CTX)
                self._stream_to_file(resp2, dest_path)
            else:
                self._stream_to_file(resp, dest_path)

    def _extract_archive(self, archive_path, extract_dir):
        proc = subprocess.Popen(
            [SEVEN_ZZ, "x", "-y", "-bsp1", f"-o{extract_dir}", archive_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        tail = []
        while True:
            ch = proc.stdout.read(64)
            if not ch:
                break
            m = re.findall(rb"(\d+)%", ch)
            if m:
                pct = float(m[-1])
                with self.lock:
                    self.progress_pct = min(100.0, pct)
                    self.progress_detail = f"Extraindo {os.path.basename(archive_path)}: {int(pct)}%"
            tail.append(ch.decode("utf-8", "ignore"))
            if len(tail) > 15:
                tail.pop(0)
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"Erro na extracao de {os.path.basename(archive_path)} (codigo {rc}).")

    def _bg_install(self, item):
        fid = item["id"]
        name = item["name"]
        shutil.rmtree(TMP_ROOT, ignore_errors=True)
        os.makedirs(TMP_ROOT, exist_ok=True)
        extract_dir = os.path.join(TMP_ROOT, "extracted")
        os.makedirs(extract_dir, exist_ok=True)

        try:
            # 1. Download (single file or all files inside folder)
            if item.get("is_folder"):
                files = fetch_folder_archives(fid)
                if not files:
                    raise RuntimeError("Nenhum arquivo .rar/.zip/.7z encontrado dentro da pasta.")
                downloaded_paths = []
                total_f = len(files)
                for i, fentry in enumerate(files, 1):
                    with self.lock:
                        self.progress_step = f"1/3 Baixando parte {i}/{total_f}..."
                        self.progress_pct = 0.0
                        self.progress_detail = fentry["name"]
                    dest = os.path.join(TMP_ROOT, fentry["name"])
                    self._download_single(fentry["id"], dest)
                    downloaded_paths.append(dest)

                # If multi-part (.part1.rar / .part01.rar / .001), extract only part 1
                part1 = [p for p in downloaded_paths if re.search(r"\.(part0*1\.rar|001)$", p, re.I)]
                to_extract = part1 if part1 else downloaded_paths
            else:
                archive_path = os.path.join(TMP_ROOT, name)
                self._download_single(fid, archive_path)
                to_extract = [archive_path]

            # 2. Extract
            with self.lock:
                self.progress_step = "2/3 Descompactando arquivo..."
                self.progress_pct = 0.0
                self.progress_detail = "Isso pode levar alguns minutos em arquivos grandes."

            for arc in to_extract:
                self._extract_archive(arc, extract_dir)

            # 3. Install
            with self.lock:
                self.progress_step = "3/3 Organizando pastas no cartao SD..."
                self.progress_pct = 95.0
                self.progress_detail = "Movendo para Roms/PORTS, Data/ports e Imgs/PORTS"

            layout, payload_root = find_sd_payload_root(extract_dir)
            if not payload_root:
                raise RuntimeError("Estrutura nao reconhecida (esperado Roms/Data/Imgs ou .sh).")

            total_items, installed_sh = install_extracted_payload(layout, payload_root)
            if total_items == 0:
                raise RuntimeError("Nenhum arquivo valido de port encontrado.")

            shutil.rmtree(TMP_ROOT, ignore_errors=True)
            with self.lock:
                self.refresh_installed_flags()
                self.progress_pct = 100.0
                self.state = "DONE"
                sh_txt = ", ".join(installed_sh) if installed_sh else item["title"]
                self.status_msg = f"Instalado: {sh_txt}"

        except Exception as e:
            shutil.rmtree(TMP_ROOT, ignore_errors=True)
            with self.lock:
                self.state = "ERROR"
                self.error_msg = str(e)

    def _stream_to_file(self, resp, dest_path):
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        start_t = time.time()
        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                elapsed = max(time.time() - start_t, 0.1)
                speed = downloaded / elapsed
                with self.lock:
                    if total > 0:
                        self.progress_pct = min(100.0, downloaded * 100.0 / total)
                        self.progress_detail = f"{format_size(downloaded)} / {format_size(total)}  ({format_size(speed)}/s)"
                    else:
                        self.progress_detail = f"Baixado: {format_size(downloaded)}  ({format_size(speed)}/s)"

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

    def handle_action(self, act):
        if self.state == "LIST":
            if act == "Y":
                self.kb_row = 0
                self.kb_col = 0
                self.state = "SEARCH"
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

        elif self.state in ("DONE", "ERROR"):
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
        sub = f"Por Rhuan Felipe  •  {len(self.items)} ports no Drive" if self.items else "Por Rhuan Felipe  •  Google Drive"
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
                    self.draw_text("Carregando capa...", 976, 236, self.font_sm, C_MUTED, align="center")

                self.draw_text(cur["title"], 728, 404, self.font_lg, C_TEXT, max_w=496)
                self.draw_text(f"Arquivo: {cur['name']}", 728, 444, self.font_sm, C_MUTED, max_w=496)
                det = self.get_item_details(cur)
                if det:
                    part_info = f"{len(det['parts'])} parte(s)" if cur.get("is_folder") else cur["ext"]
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
            self.draw_rect(200, 220, 880, 250, C_PANEL)
            self.draw_rect(200, 220, 880, 250, C_BORDER, fill=False)
            with self.lock:
                step = self.progress_step
                pct = self.progress_pct
                detail = self.progress_detail
            self.draw_text(step, W // 2, 255, self.font_lg, C_TEXT, align="center")
            self.draw_rect(260, 325, 760, 34, (14, 17, 23, 255))
            self.draw_rect(260, 325, 760, 34, C_BORDER, fill=False)
            fill_w = int(756 * max(0.0, min(100.0, pct)) / 100.0)
            if fill_w > 0:
                self.draw_rect(262, 327, fill_w, 30, C_GREEN)
            self.draw_text(detail, W // 2, 382, self.font_md, C_MUTED, align="center", max_w=820)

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
            self.draw_text(self.error_msg, W // 2, 315, self.font_sm, C_TEXT, align="center", max_w=860)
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
        else:
            b_txt = "[B] Limpar Busca" if self.search_query else "[B] Sair"
            legend = f"[Cima/Baixo] Navegar    [L1/R1] Pagina    [A] Instalar    [Y] Buscar    [X] Atualizar    {b_txt}"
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

            self.render()
            sdl2.SDL_Delay(16)

        self.evdev.close()
        sdl2.ext.quit()


if __name__ == "__main__":
    app = AppGUI()
    app.run()
