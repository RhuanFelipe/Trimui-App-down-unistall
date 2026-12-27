#!/usr/bin/env python3
import glob
import os
import select
import shutil
import struct
import threading
import time

import sdl2
import sdl2.ext

SD_ROOT = "/mnt/SDCARD"
ROMS_PORTS = os.path.join(SD_ROOT, "Roms", "PORTS")
DATA_PORTS = os.path.join(SD_ROOT, "Data", "ports")
IMGS_PORTS = os.path.join(SD_ROOT, "Imgs", "PORTS")

FONT_PATH = os.path.join(SD_ROOT, "System", "resources", "DejaVuSans.ttf")
if not os.path.isfile(FONT_PATH):
    FONT_PATH = os.path.join(SD_ROOT, "Apps", "PortMaster", "PortMaster", "pylibs", "resources", "DejaVuSans.ttf")

W, H = 1280, 720

C_BG = (14, 17, 23, 255)
C_PANEL = (24, 29, 39, 255)
C_BORDER = (48, 56, 72, 255)
C_TOPBAR = (20, 24, 33, 255)
C_ACCENT = (31, 111, 235, 255)
C_GREEN = (46, 160, 67, 255)
C_RED = (218, 54, 51, 255)
C_YELLOW = (210, 153, 34, 255)
C_TEXT = (240, 246, 252, 255)
C_MUTED = (139, 148, 158, 255)
C_BADGE = (40, 48, 64, 255)


def get_free_sd_gb():
    try:
        st = os.statvfs(SD_ROOT)
        return (st.f_bavail * st.f_frsize) / (1024 ** 3)
    except Exception:
        return 0.0


def format_size(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} B"
    for unit in ("KB", "MB", "GB"):
        num_bytes /= 1024.0
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
    return f"{num_bytes:.1f} TB"


def dir_size_bytes(path):
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except Exception:
                pass
    return total


def scan_orphans():
    sh_files = []
    sh_contents = {}
    sh_stems = set()

    if os.path.isdir(ROMS_PORTS):
        for f in os.listdir(ROMS_PORTS):
            if f.lower().endswith(".sh") and os.path.isfile(os.path.join(ROMS_PORTS, f)):
                sh_files.append(f)
                sh_stems.add(os.path.splitext(f)[0].lower())
                try:
                    with open(os.path.join(ROMS_PORTS, f), "r", encoding="utf-8", errors="ignore") as fp:
                        sh_contents[f] = fp.read().lower()
                except Exception:
                    sh_contents[f] = ""

    orphans = []

    # 1. Scan Data/ports/*
    if os.path.isdir(DATA_PORTS):
        for d in sorted(os.listdir(DATA_PORTS)):
            full = os.path.join(DATA_PORTS, d)
            if not os.path.isdir(full):
                continue
            if d == "_baixarport_tmp":
                sz = dir_size_bytes(full)
                orphans.append({"kind": "TEMP", "name": d, "path": full, "is_dir": True, "bytes": sz})
                continue
            dl = d.lower()
            matched = any(dl in txt or dl in sf.lower() for sf, txt in sh_contents.items())
            if not matched:
                sz = dir_size_bytes(full)
                orphans.append({"kind": "DATA", "name": d, "path": full, "is_dir": True, "bytes": sz})

    # 2. Scan Imgs/PORTS/*
    if os.path.isdir(IMGS_PORTS):
        for f in sorted(os.listdir(IMGS_PORTS)):
            full = os.path.join(IMGS_PORTS, f)
            if not os.path.isfile(full):
                continue
            stem = os.path.splitext(f)[0].lower()
            if stem not in sh_stems:
                try:
                    sz = os.path.getsize(full)
                except Exception:
                    sz = 0
                orphans.append({"kind": "CAPA", "name": f, "path": full, "is_dir": False, "bytes": sz})

    orphans.sort(key=lambda x: -x["bytes"])
    return orphans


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
                        307: "Y",
                        308: "X",
                    }.get(code)
                elif ev_type == 3:
                    if code == 17:
                        act = "UP" if value < 0 else ("DOWN" if value > 0 else None)
                if act:
                    actions.append(act)
        return actions


class LimparPortsGUI:
    def __init__(self):
        sdl2.ext.init(controller=False)
        self.window = sdl2.ext.Window(
            "Limpar Ports",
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

        self.evdev = EvdevInput()
        self.orphans = []
        self.idx = 0
        self.scroll = 0
        self.visible_rows = 10

        self.state = "SCANNING"  # SCANNING, LIST, CONFIRM_ALL, CONFIRM_ONE, CLEANING, DONE
        self.status_msg = "Verificando sobras de ports no SD..."
        self.freed_bytes = 0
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
            if len(self.text_cache) > 300:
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

    def start_scan(self):
        self.state = "SCANNING"
        self.status_msg = "Verificando pastas Data/ports e Imgs/PORTS..."
        threading.Thread(target=self._bg_scan, daemon=True).start()

    def _bg_scan(self):
        found = scan_orphans()
        with self.lock:
            self.orphans = found
            self.idx = 0
            self.scroll = 0
            self.state = "LIST"

    def start_clean(self, targets):
        self.state = "CLEANING"
        self.freed_bytes = 0
        self.status_msg = "Removendo arquivos orfaos do SD..."
        threading.Thread(target=self._bg_clean, args=(list(targets),), daemon=True).start()

    def _bg_clean(self, targets):
        freed = 0
        for i, item in enumerate(targets, 1):
            with self.lock:
                self.status_msg = f"Apagando ({i}/{len(targets)}): {item['name']}..."
            try:
                if os.path.islink(item["path"]):
                    os.unlink(item["path"])
                    freed += item["bytes"]
                elif item["is_dir"] and os.path.isdir(item["path"]):
                    shutil.rmtree(item["path"], ignore_errors=True)
                    if not os.path.exists(item["path"]):
                        freed += item["bytes"]
                elif not item["is_dir"] and os.path.isfile(item["path"]):
                    os.remove(item["path"])
                    freed += item["bytes"]
            except Exception:
                pass
        cache_db = os.path.join(ROMS_PORTS, "PORTS_cache7.db")
        if os.path.exists(cache_db):
            try:
                os.remove(cache_db)
            except Exception:
                pass
        found = scan_orphans()
        with self.lock:
            self.freed_bytes = freed
            self.orphans = found
            self.idx = 0
            self.scroll = 0
            self.state = "DONE"

    def handle_action(self, act):
        if self.state == "LIST":
            if act == "B":
                self.running = False
                return
            if act == "X":
                self.start_scan()
                return
            total = len(self.orphans)
            if total == 0:
                if act == "A":
                    self.running = False
                return
            if act == "UP":
                self.idx = (self.idx - 1) % total
            elif act == "DOWN":
                self.idx = (self.idx + 1) % total
            elif act == "A":
                self.state = "CONFIRM_ALL"
            elif act == "Y":
                self.state = "CONFIRM_ONE"

            if self.idx < self.scroll:
                self.scroll = self.idx
            elif self.idx >= self.scroll + self.visible_rows:
                self.scroll = self.idx - self.visible_rows + 1

        elif self.state == "CONFIRM_ALL":
            if act == "A":
                self.start_clean(self.orphans)
            elif act == "B":
                self.state = "LIST"

        elif self.state == "CONFIRM_ONE":
            if act == "A" and self.orphans:
                self.start_clean([self.orphans[self.idx]])
            elif act == "B":
                self.state = "LIST"

        elif self.state == "DONE":
            if act in ("A", "B"):
                self.state = "LIST"

    def render(self):
        self.renderer.clear(C_BG)

        # Top Bar
        self.draw_rect(0, 0, W, 64, C_TOPBAR)
        self.draw_rect(0, 63, W, 1, C_BORDER)
        self.draw_text("Limpar Ports", 32, 16, self.font_lg, C_TEXT)
        self.draw_text("Por Rhuan Felipe  •  Limpeza de Sobras no SD", 235, 22, self.font_sm, C_MUTED)
        free_gb = get_free_sd_gb()
        self.draw_text(f"SD Livre: {free_gb:.1f} GB", W - 32, 20, self.font_md, C_GREEN if free_gb > 2 else C_YELLOW, align="right")

        if self.state in ("SCANNING", "CLEANING"):
            self.draw_rect(220, 260, 840, 170, C_PANEL)
            self.draw_rect(220, 260, 840, 170, C_BORDER, fill=False)
            with self.lock:
                msg = self.status_msg
            self.draw_text(msg, W // 2, 330, self.font_md, C_TEXT, align="center", max_w=780)

        elif self.state in ("LIST", "CONFIRM_ALL", "CONFIRM_ONE"):
            self.draw_rect(32, 84, 1216, 560, C_PANEL)
            self.draw_rect(32, 84, 1216, 560, C_BORDER, fill=False)

            total_bytes = sum(x["bytes"] for x in self.orphans)
            if not self.orphans:
                self.draw_text("Nenhum arquivo orfao encontrado!", W // 2, 300, self.font_lg, C_GREEN, align="center")
                self.draw_text("Seu cartao SD esta limpo (todos os dados tem .sh correspondente).", W // 2, 355, self.font_md, C_MUTED, align="center")
            else:
                self.draw_text(
                    f"Sobras encontradas ({len(self.orphans)})  —  Total recuperavel: {format_size(total_bytes)}",
                    56,
                    98,
                    self.font_md,
                    C_YELLOW,
                )
                row_h = 48
                end = min(len(self.orphans), self.scroll + self.visible_rows)
                for row_i, i in enumerate(range(self.scroll, end)):
                    it = self.orphans[i]
                    ry = 140 + row_i * row_h
                    selected = (i == self.idx)
                    if selected:
                        self.draw_rect(48, ry, 1184, row_h - 4, C_ACCENT)
                    badge_col = C_RED if it["kind"] == "DATA" else C_BADGE
                    self.draw_rect(64, ry + 8, 86, 28, badge_col)
                    self.draw_text(it["kind"], 107, ry + 12, self.font_sm, C_TEXT, align="center")
                    self.draw_text(it["name"], 170, ry + 10, self.font_md, C_TEXT, max_w=820)
                    self.draw_text(format_size(it["bytes"]), 1210, ry + 10, self.font_md, C_YELLOW, align="right")

            if self.state == "CONFIRM_ALL" and self.orphans:
                self.draw_rect(220, 210, 840, 280, (18, 22, 30, 255))
                self.draw_rect(220, 210, 840, 280, C_RED, fill=False)
                self.draw_text("Limpar Todas as Sobras?", W // 2, 240, self.font_lg, C_RED, align="center")
                self.draw_text(f"{len(self.orphans)} item(ns)  —  Liberar {format_size(total_bytes)}", W // 2, 295, self.font_md, C_TEXT, align="center")
                self.draw_text("Remove definitivamente pastas e capas de ports ja excluidos.", W // 2, 332, self.font_sm, C_MUTED, align="center")
                self.draw_rect(310, 395, 300, 56, C_RED)
                self.draw_text("[A] Limpar Tudo", 460, 410, self.font_md, C_TEXT, align="center")
                self.draw_rect(670, 395, 300, 56, C_BADGE)
                self.draw_text("[B] Cancelar", 820, 410, self.font_md, C_TEXT, align="center")

            elif self.state == "CONFIRM_ONE" and self.orphans:
                cur = self.orphans[self.idx]
                self.draw_rect(220, 210, 840, 280, (18, 22, 30, 255))
                self.draw_rect(220, 210, 840, 280, C_RED, fill=False)
                self.draw_text("Apagar Item Selecionado?", W // 2, 240, self.font_lg, C_RED, align="center")
                self.draw_text(f"{cur['name']}  ({format_size(cur['bytes'])})", W // 2, 295, self.font_md, C_TEXT, align="center", max_w=780)
                self.draw_rect(310, 395, 300, 56, C_RED)
                self.draw_text("[A] Apagar", 460, 410, self.font_md, C_TEXT, align="center")
                self.draw_rect(670, 395, 300, 56, C_BADGE)
                self.draw_text("[B] Cancelar", 820, 410, self.font_md, C_TEXT, align="center")

        elif self.state == "DONE":
            self.draw_rect(220, 220, 840, 250, C_PANEL)
            self.draw_rect(220, 220, 840, 250, C_GREEN, fill=False)
            self.draw_text("Limpeza Concluida!", W // 2, 255, self.font_lg, C_GREEN, align="center")
            self.draw_text(f"Espaco liberado: {format_size(self.freed_bytes)}", W // 2, 315, self.font_md, C_TEXT, align="center")
            self.draw_rect(490, 395, 300, 50, C_ACCENT)
            self.draw_text("[A] Continuar", W // 2, 408, self.font_md, C_TEXT, align="center")

        # Bottom Legend
        self.draw_rect(0, 662, W, 58, C_TOPBAR)
        self.draw_rect(0, 662, W, 1, C_BORDER)
        if self.orphans:
            legend = "[Cima/Baixo] Navegar    [A] Limpar Tudo    [Y] Apagar Selecionado    [X] Re-escanear    [B] Sair"
        else:
            legend = "[X] Re-escanear    [A / B] Sair"
        self.draw_text(legend, W // 2, 680, self.font_sm, C_MUTED, align="center")

        self.renderer.present()

    def run(self):
        self.start_scan()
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
                    elif sym == sdl2.SDLK_y:
                        self.handle_action("Y")
                    elif sym == sdl2.SDLK_x:
                        self.handle_action("X")

            for act in self.evdev.poll():
                self.handle_action(act)

            self.render()
            sdl2.SDL_Delay(16)

        self.evdev.close()
        self.text_cache.clear()
        sdl2.ext.quit()


if __name__ == "__main__":
    app = LimparPortsGUI()
    app.run()
