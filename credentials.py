# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Store the Tripo connection in the current user's OS credential store."""

import subprocess
import sys

from .service import Connection


_SERVICE = "Nexus Tripo"
_ACCOUNT = "Tripo API"


def _mac_item(command, *, value=None):
    args = ["/usr/bin/security", command, "-s", _SERVICE, "-a", _ACCOUNT]
    data = None
    if command == "find-generic-password":
        args.append("-w")
    elif value is not None:
        # Pass hex over stdin so neither the key nor its encoding appears in argv.
        args = ["/usr/bin/security", "-i"]
        data = (
            f'add-generic-password -s "{_SERVICE}" -a "{_ACCOUNT}" -U -X '
            f"{value.hex()}\n"
        ).encode("ascii")
    result = subprocess.run(args, input=data, capture_output=True)
    if result.returncode == 44 and value is None:  # errSecItemNotFound
        return None
    if result.returncode:
        raise OSError("无法访问登录钥匙串，请解锁后重试。")
    return result.stdout.rstrip(b"\n")


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as wt

    class _Credential(ctypes.Structure):
        _fields_ = [
            ("flags", wt.DWORD),
            ("type", wt.DWORD),
            ("target", wt.LPWSTR),
            ("comment", wt.LPWSTR),
            ("last_written", wt.FILETIME),
            ("size", wt.DWORD),
            ("blob", ctypes.c_void_p),
            ("persist", wt.DWORD),
            ("attribute_count", wt.DWORD),
            ("attributes", ctypes.c_void_p),
            ("alias", wt.LPWSTR),
            ("username", wt.LPWSTR),
        ]

    _win = ctypes.WinDLL("Advapi32", use_last_error=True)
    _pointer = ctypes.POINTER(_Credential)
    _win.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(_pointer)]
    _win.CredWriteW.argtypes = [_pointer, wt.DWORD]
    _win.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    _win.CredFree.argtypes = [ctypes.c_void_p]
    _win.CredFree.restype = None
    _GENERIC = 1
    _LOCAL_MACHINE = 2  # Persistent for this Windows user on this device.

    def _win_check(ok, *, allow_missing=False):
        if ok:
            return True
        if allow_missing and ctypes.get_last_error() == 1168:  # ERROR_NOT_FOUND
            return False
        raise OSError("无法访问 Windows 凭据管理器，请检查当前用户的凭据设置。")


def load():
    if sys.platform == "win32":
        entry = _pointer()
        if not _win_check(
            _win.CredReadW(_SERVICE, _GENERIC, 0, ctypes.byref(entry)),
            allow_missing=True,
        ):
            return None
        try:
            value = ctypes.string_at(entry.contents.blob, entry.contents.size)
        finally:
            _win.CredFree(entry)
    else:
        value = _mac_item("find-generic-password")
    if not value:
        return None
    raw = value.decode("utf-8")
    if raw.startswith("cn:"):
        return Connection("cn", raw[3:])
    return Connection("global", raw)


def save(key):
    value = (("cn:" if key.region == "cn" else "") + key.secret).encode("utf-8")
    if sys.platform == "win32":
        buffer = ctypes.create_string_buffer(value)
        entry = _Credential(
            type=_GENERIC,
            target=_SERVICE,
            size=len(value),
            blob=ctypes.cast(buffer, ctypes.c_void_p),
            persist=_LOCAL_MACHINE,
            username=_ACCOUNT,
        )
        _win_check(_win.CredWriteW(ctypes.byref(entry), 0))
    else:
        _mac_item("add-generic-password", value=value)


def forget():
    if sys.platform == "win32":
        _win_check(_win.CredDeleteW(_SERVICE, _GENERIC, 0), allow_missing=True)
    else:
        _mac_item("delete-generic-password")
