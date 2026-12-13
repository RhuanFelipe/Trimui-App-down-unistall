"""
Helper module around the system's libcrypto/libssl library if available for IGE mode.
"""
import ctypes
import ctypes.util
import glob
import logging
import os
import platform
import sys

__log__ = logging.getLogger(__name__)


def _has_aes_ige(lib_obj):
    return (
        hasattr(lib_obj, "AES_set_decrypt_key")
        and hasattr(lib_obj, "AES_set_encrypt_key")
        and hasattr(lib_obj, "AES_ige_encrypt")
    )


def _find_ssl_lib():
    candidates = []

    if sys.platform == "darwin":
        release, _version_info, _machine = platform.mac_ver()
        ver, major, *_ = release.split(".")
        if int(ver) > 10 or (int(ver) == 10 and int(major) > 14):
            for name in ("libssl.46", "libssl.44", "libssl.42"):
                found = ctypes.util.find_library(name)
                if found:
                    candidates.append(found)

    # Search common embedded/Linux directories directly (works even without ldconfig/gcc)
    search_dirs = []
    ld_path = os.environ.get("LD_LIBRARY_PATH", "")
    for d in ld_path.split(":"):
        if d and os.path.isdir(d):
            search_dirs.append(d)
    for d in (
        "/mnt/SDCARD/System/lib",
        "/usr/trimui/lib",
        "/lib",
        "/usr/lib",
        "/usr/local/lib",
        "/lib/aarch64-linux-gnu",
        "/usr/lib/aarch64-linux-gnu",
    ):
        if d not in search_dirs and os.path.isdir(d):
            search_dirs.append(d)

    for name in (
        "libcrypto.so.3",
        "libcrypto.so.1.1",
        "libcrypto.so.1.0.0",
        "libcrypto.so",
        "libssl.so.3",
        "libssl.so.1.1",
        "libssl.so",
    ):
        candidates.append(name)

    for d in search_dirs:
        for pat in ("libcrypto.so*", "libssl.so*"):
            for p in sorted(glob.glob(os.path.join(d, pat))):
                if os.path.isfile(p):
                    candidates.append(p)

    for lib_name in ("crypto", "ssl"):
        found = ctypes.util.find_library(lib_name)
        if found:
            candidates.append(found)

    seen = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        try:
            lib_obj = ctypes.cdll.LoadLibrary(cand)
            if _has_aes_ige(lib_obj):
                print(f"[TG-AES] Loaded native crypto: {cand}", flush=True)
                return lib_obj
        except OSError:
            continue

    raise OSError("no libcrypto/libssl with AES_ige_encrypt found")


try:
    _libssl = _find_ssl_lib()
except OSError as e:
    __log__.info("Failed to load SSL library: %s (%s)", type(e), e)
    print(f"[TG-AES] Native crypto not found ({e}), using slow pyaes", flush=True)
    _libssl = None

if not _libssl:
    decrypt_ige = None
    encrypt_ige = None
else:
    AES_ENCRYPT = ctypes.c_int(1)
    AES_DECRYPT = ctypes.c_int(0)
    AES_MAXNR = 14

    class AES_KEY(ctypes.Structure):
        """Helper class representing an AES key"""
        _fields_ = [
            ("rd_key", ctypes.c_uint32 * (4 * (AES_MAXNR + 1))),
            ("rounds", ctypes.c_uint),
        ]

    def decrypt_ige(cipher_text, key, iv):
        aes_key = AES_KEY()
        klen = len(key)
        ilen = len(cipher_text)
        key_buf = (ctypes.c_ubyte * klen).from_buffer_copy(key)
        iv_buf = (ctypes.c_ubyte * len(iv)).from_buffer_copy(iv)
        in_buf = (ctypes.c_ubyte * ilen).from_buffer_copy(cipher_text)
        out_buf = (ctypes.c_ubyte * ilen)()

        _libssl.AES_set_decrypt_key(key_buf, ctypes.c_int(8 * klen), ctypes.byref(aes_key))
        _libssl.AES_ige_encrypt(
            in_buf,
            out_buf,
            ctypes.c_size_t(ilen),
            ctypes.byref(aes_key),
            iv_buf,
            AES_DECRYPT,
        )

        return ctypes.string_at(out_buf, ilen)

    def encrypt_ige(plain_text, key, iv):
        aes_key = AES_KEY()
        klen = len(key)
        ilen = len(plain_text)
        key_buf = (ctypes.c_ubyte * klen).from_buffer_copy(key)
        iv_buf = (ctypes.c_ubyte * len(iv)).from_buffer_copy(iv)
        in_buf = (ctypes.c_ubyte * ilen).from_buffer_copy(plain_text)
        out_buf = (ctypes.c_ubyte * ilen)()

        _libssl.AES_set_encrypt_key(key_buf, ctypes.c_int(8 * klen), ctypes.byref(aes_key))
        _libssl.AES_ige_encrypt(
            in_buf,
            out_buf,
            ctypes.c_size_t(ilen),
            ctypes.byref(aes_key),
            iv_buf,
            AES_ENCRYPT,
        )

        return ctypes.string_at(out_buf, ilen)
