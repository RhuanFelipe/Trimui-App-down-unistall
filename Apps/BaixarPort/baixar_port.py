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
import termios
import time
import tty
import urllib.error
import urllib.request

SD_ROOT = "/mnt/SDCARD"
APP_DIR = os.path.join(SD_ROOT, "Apps", "BaixarPort")
DRIVE_SOURCES_PATH = os.path.join(APP_DIR, "drive_sources.json")
TMP_ROOT = os.path.join(SD_ROOT, "Data", "ports", "_baixarport_tmp")
SEVEN_ZZ = os.path.join(SD_ROOT, "System", "bin", "7zz")
USER_AGENT = "Mozilla/5.0 (X11; Linux aarch64)"

PAGE_SIZE = 12


def get_ssl_context():
    for ca_path in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/mnt/SDCARD/System/etc/ssl/certs/ca-certificates.crt",
    ):
        if os.path.isfile(ca_path):
            return ssl.create_default_context(cafile=ca_path)
    return ssl._create_unverified_context()


SSL_CTX = get_ssl_context()

# ANSI colors
RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
DIM = "\033[90m"
REV = "\033[7m"


def clear_screen():
    sys.stdout.write("\033[2J\033[H")
    sys.stdout.flush()


def open_evdev_devices():
    fds = []
    for path in sorted(glob.glob("/dev/input/event*")):
        ev_name = os.path.basename(path)
        sys_name = f"/sys/class/input/{ev_name}/device/name"
        try:
            with open(sys_name, "r", encoding="utf-8", errors="ignore") as f:
                dev_name = f.read().strip().lower()
            if "gptokeyb" in dev_name or "uinput" in dev_name:
                continue
        except Exception:
            pass
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            fds.append(fd)
        except Exception:
            pass
    return fds


def close_evdev_devices(fds):
    for fd in fds:
        try:
            os.close(fd)
        except Exception:
            pass


def decode_evdev_event(ev_type, code, value):
    # EV_KEY (1): value 1 = press, 2 = repeat
    if ev_type == 1 and value in (1, 2):
        key_map = {
            103: "UP", 544: "UP",
            108: "DOWN", 545: "DOWN",
            105: "LEFT", 546: "LEFT",
            106: "RIGHT", 547: "RIGHT",
            28: "ENTER", 57: "ENTER", 305: "ENTER", 315: "ENTER",
            1: "ESC", 14: "ESC", 304: "ESC", 314: "ESC", 316: "ESC",
            307: "r",
            310: "PGUP",
            311: "PGDN",
        }
        return key_map.get(code)
    # EV_ABS (3): D-Pad hat
    if ev_type == 3:
        if code == 17:
            if value < 0:
                return "UP"
            if value > 0:
                return "DOWN"
        if code == 16:
            if value < 0:
                return "LEFT"
            if value > 0:
                return "RIGHT"
    return None


def read_key():
    stdin_fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(stdin_fd)
    ev_fds = open_evdev_devices()
    try:
        tty.setraw(stdin_fd)
        watch_fds = [stdin_fd] + ev_fds
        while True:
            readable, _, _ = select.select(watch_fds, [], [])
            for fd in readable:
                if fd == stdin_fd:
                    ch = sys.stdin.read(1)
                    if ch == "\x1b":
                        # Drain any trailing escape sequence without treating bare ESC as exit
                        while select.select([sys.stdin], [], [], 0.02)[0]:
                            sys.stdin.read(1)
                        continue
                    if ch in ("\r", "\n"):
                        return "ENTER"
                    if ch in ("\x03", "q"):
                        return "ESC"
                    return ch.lower()
                else:
                    try:
                        data = os.read(fd, 24 * 16)
                    except BlockingIOError:
                        continue
                    for off in range(0, len(data) - 23, 24):
                        _, _, ev_type, code, value = struct.unpack("llHHi", data[off:off + 24])
                        mapped = decode_evdev_event(ev_type, code, value)
                        if mapped:
                            return mapped
    finally:
        close_evdev_devices(ev_fds)
        termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_settings)


def wait_any_key(prompt="Pressione [A] ou [B] para continuar..."):
    print(f"\n{YELLOW}{prompt}{RESET}")
    sys.stdout.flush()
    read_key()


def format_size(num_bytes):
    if not num_bytes or num_bytes < 0:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def get_free_sd_space():
    try:
        st = os.statvfs(SD_ROOT)
        return st.f_bavail * st.f_frsize
    except Exception:
        return 0


def decode_drive_name(raw_name):
    s = raw_name.replace("\\x27", "'").replace("\\x22", '"').replace("\\x26", "&")
    s = s.replace("\\u0027", "'").replace("\\u0026", "&")
    return html.unescape(s)


def load_first_drive_folder_id():
    if not os.path.isfile(DRIVE_SOURCES_PATH):
        return None
    try:
        with open(DRIVE_SOURCES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            fid = str(data[0].get("folder_id") or "").strip()
            return fid or None
    except Exception:
        pass
    return None


def fetch_drive_files(folder_id):
    folder_url = f"https://drive.google.com/drive/folders/{folder_id}"
    req = urllib.request.Request(folder_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25, context=SSL_CTX) as resp:
        raw = resp.read().decode("utf-8", "ignore")

    unesc = raw.replace("\\x22", '"').replace("\\x5b", "[").replace("\\x5d", "]")
    pattern = rf'"([a-zA-Z0-9_-]{{25,45}})",\["{re.escape(folder_id)}"\],"([^"]+\.(?:zip|rar|7z))"'
    matches = re.findall(pattern, unesc, re.IGNORECASE)

    seen = set()
    items = []
    for fid, raw_name in matches:
        if fid in seen:
            continue
        seen.add(fid)
        name = decode_drive_name(raw_name)
        items.append({"id": fid, "name": name})

    items.sort(key=lambda x: x["name"].lower())
    return items


def draw_header(title, subtitle=""):
    clear_screen()
    free_gb = get_free_sd_space() / (1024 ** 3)
    print(f"{BOLD}{CYAN}=================================================={RESET}")
    print(f"{BOLD}{CYAN} BAIXAR PORT - Drive         SD Livre: {free_gb:4.1f} GB{RESET}")
    print(f"{BOLD}{CYAN}=================================================={RESET}")
    if title:
        print(f"{BOLD}{title}{RESET}")
    if subtitle:
        print(f"{DIM}{subtitle}{RESET}")
    print()


def parse_drive_html_error(body):
    low = body.lower()
    if "quota exceeded" in low or "too many users have viewed or downloaded" in low:
        return "Limite de download do Google Drive excedido para este arquivo. Aguarde ate 24h e tente novamente."
    m_title = re.search(r"<title>(.*?)</title>", body, re.I | re.S)
    if m_title:
        title = html.unescape(" ".join(m_title.group(1).split()))
        if title:
            return f"Google Drive retornou HTML: {title}"
    return "Google Drive retornou HTML em vez do arquivo."


def download_file(file_id, dest_path, filename):
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45, context=SSL_CTX) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            body = resp.read().decode("utf-8", "ignore")
            m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', body)
            m_conf = re.search(r'name="confirm"\s+value="([^"]+)"', body)
            if m_uuid:
                conf = m_conf.group(1) if m_conf else "t"
                url2 = (
                    f"https://drive.usercontent.google.com/download?id={file_id}"
                    f"&export=download&confirm={conf}&uuid={m_uuid.group(1)}"
                )
                req2 = urllib.request.Request(url2, headers={"User-Agent": USER_AGENT})
                return stream_download(req2, dest_path, filename)
            raise RuntimeError(parse_drive_html_error(body))
        return stream_download_resp(resp, dest_path, filename)


def stream_download(req, dest_path, filename):
    with urllib.request.urlopen(req, timeout=45, context=SSL_CTX) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            body = resp.read().decode("utf-8", "ignore")
            raise RuntimeError(parse_drive_html_error(body))
        return stream_download_resp(resp, dest_path, filename)


def stream_download_resp(resp, dest_path, filename):
    total = int(resp.headers.get("Content-Length") or 0)
    downloaded = 0
    start_t = time.time()
    last_draw = 0.0
    chunk_size = 262144  # 256 KB

    with open(dest_path, "wb") as f:
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            now = time.time()
            if now - last_draw >= 0.25 or (total and downloaded >= total):
                last_draw = now
                elapsed = max(now - start_t, 0.1)
                speed = downloaded / elapsed
                if total > 0:
                    pct = min(100.0, downloaded * 100.0 / total)
                    bars = int(pct / 4)
                    bar_str = "#" * bars + "-" * (25 - bars)
                    line = (
                        f"\r  [{bar_str}] {pct:5.1f}%  "
                        f"{format_size(downloaded)}/{format_size(total)}  "
                        f"({format_size(speed)}/s)   "
                    )
                else:
                    line = f"\r  Baixado: {format_size(downloaded)}  ({format_size(speed)}/s)   "
                sys.stdout.write(line)
                sys.stdout.flush()
    print()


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

    # Force CrossMix to auto-refresh PORTS list on next open
    cache_db = os.path.join(SD_ROOT, "Roms", "PORTS", "PORTS_cache7.db")
    if os.path.exists(cache_db):
        try:
            os.remove(cache_db)
        except Exception:
            pass

    return total_items, installed_sh


def process_install(item):
    name = item["name"]
    fid = item["id"]

    draw_header(f"Instalando: {name}")
    print(f"  [A] Confirmar download e instalacao    [B] Cancelar")
    sys.stdout.flush()
    while True:
        k = read_key()
        if k in ("ESC", "b", "LEFT"):
            return
        if k in ("ENTER", "a"):
            break

    shutil.rmtree(TMP_ROOT, ignore_errors=True)
    os.makedirs(TMP_ROOT, exist_ok=True)
    archive_path = os.path.join(TMP_ROOT, name)
    extract_dir = os.path.join(TMP_ROOT, "extracted")
    os.makedirs(extract_dir, exist_ok=True)

    try:
        print(f"\n{CYAN}1/3 Baixando do Google Drive...{RESET}")
        download_file(fid, archive_path, name)

        print(f"\n{CYAN}2/3 Descompactando (aguarde, pode levar alguns min)...{RESET}")
        sys.stdout.flush()
        proc = subprocess.Popen(
            [SEVEN_ZZ, "x", "-y", "-bsp1", f"-o{extract_dir}", archive_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        last_pct = b""
        tail_lines = []
        while True:
            ch = proc.stdout.read(64)
            if not ch:
                break
            m = re.findall(rb"(\d+%)", ch)
            if m and m[-1] != last_pct:
                last_pct = m[-1]
                sys.stdout.write(f"\r  Extraindo: {last_pct.decode('ascii', 'ignore')}   ")
                sys.stdout.flush()
            tail_lines.append(ch.decode("utf-8", "ignore"))
            if len(tail_lines) > 20:
                tail_lines.pop(0)
        rc = proc.wait()
        print()
        if rc != 0:
            print(f"{RED}Erro na extracao (codigo {rc}):{RESET}")
            print("".join(tail_lines)[-500:])
            wait_any_key()
            return

        print(f"{CYAN}3/3 Instalando no cartao SD...{RESET}")
        layout, payload_root = find_sd_payload_root(extract_dir)
        if not payload_root:
            print(f"{RED}Estrutura nao reconhecida (esperado Roms/Data/Imgs ou .sh).{RESET}")
            print(f"{YELLOW}Arquivos mantidos em: {extract_dir}{RESET}")
            wait_any_key()
            return

        total_items, installed_sh = install_extracted_payload(layout, payload_root)
        if total_items == 0:
            print(f"{RED}Nenhum arquivo de port encontrado para instalar.{RESET}")
            wait_any_key()
            return

        shutil.rmtree(TMP_ROOT, ignore_errors=True)
        print(f"\n{GREEN}{BOLD}CONCLUIDO! Port instalado ({layout}).{RESET}")
        if installed_sh:
            print(f"{GREEN}Launchers: {', '.join(installed_sh)}{RESET}")
        print(f"{GREEN}Lista de PORTS sera atualizada automaticamente!{RESET}")
        wait_any_key()

    except Exception as e:
        print(f"\n{RED}Falha: {e}{RESET}")
        shutil.rmtree(TMP_ROOT, ignore_errors=True)
        wait_any_key()


def main():
    folder_id = load_first_drive_folder_id()
    if not folder_id:
        draw_header("Google Drive nao configurado", "")
        print(f"{YELLOW}Nenhuma pasta do Google Drive adicionada.{RESET}")
        print(f"{YELLOW}Abra o app grafico e adicione uma pasta em Fontes.{RESET}")
        wait_any_key("Pressione qualquer tecla para sair...")
        return
    draw_header("Conectando ao Google Drive...", "Buscando lista de ports...")
    try:
        items = fetch_drive_files(folder_id)
    except Exception as e:
        print(f"{RED}Erro ao acessar Google Drive: {e}{RESET}")
        print(f"{YELLOW}Verifique se o Wi-Fi do Trimui esta conectado.{RESET}")
        wait_any_key("Pressione qualquer tecla para sair...")
        return

    if not items:
        print(f"{YELLOW}Nenhum arquivo .zip, .rar ou .7z encontrado na pasta.{RESET}")
        wait_any_key("Pressione qualquer tecla para sair...")
        return

    idx = 0
    total = len(items)

    while True:
        page = idx // PAGE_SIZE
        total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
        start = page * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)

        draw_header(
            f"Ports disponiveis ({total})  |  Pagina {page + 1}/{total_pages}",
            "Pasta fixa do Google Drive",
        )

        for i in range(start, end):
            item = items[i]
            disp = item["name"][:46]
            prefix = " > " if i == idx else "   "
            if i == idx:
                print(f"{REV}{BOLD}{prefix}{disp:<46}{RESET}")
            else:
                print(f"{prefix}{disp}")

        print()
        print(f"{CYAN}[UP/DN] Mover  [L1/R1] Pagina  [A] Instalar{RESET}")
        print(f"{CYAN}[X] Atualizar  [B] Sair{RESET}")
        sys.stdout.flush()

        k = read_key()
        if k == "UP":
            idx = (idx - 1) % total
        elif k == "DOWN":
            idx = (idx + 1) % total
        elif k in ("PGDN", "RIGHT"):
            idx = min(total - 1, idx + PAGE_SIZE)
        elif k in ("PGUP", "LEFT"):
            idx = max(0, idx - PAGE_SIZE)
        elif k in ("ENTER", "a"):
            process_install(items[idx])
        elif k == "r":
            draw_header("Atualizando lista...", "Conectando ao Google Drive...")
            try:
                items = fetch_drive_files(folder_id)
                total = len(items)
                idx = min(idx, max(0, total - 1))
            except Exception as e:
                print(f"{RED}Erro ao atualizar: {e}{RESET}")
                wait_any_key()
        elif k in ("esc", "b"):
            break


if __name__ == "__main__":
    main()
