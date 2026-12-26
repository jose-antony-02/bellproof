"""Keep secrets in Windows Credential Manager, never in a file."""

import ctypes
import json
import sys
from ctypes import wintypes

PREFIX = "Bellproof/"
GENERIC, THIS_COMPUTER, NOT_FOUND = 1, 2, 1168


class Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


class WindowsVault:
    def __init__(self, prefix=PREFIX):
        self.prefix = prefix
        self._api = None
        if sys.platform == "win32":
            self._api = ctypes.WinDLL("advapi32", use_last_error=True)
            self._api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            ctypes.POINTER(ctypes.POINTER(Credential))]
            self._api.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
            self._api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
            self._api.CredFree.argtypes = [ctypes.c_void_p]
            self._api.CredFree.restype = None

    @property
    def ready(self):
        return self._api is not None

    def _fail(self):
        raise RuntimeError(f"Windows Credential Manager said no (error {ctypes.get_last_error()}).")

    def read(self, name):
        """The saved values, or None."""
        if not self.ready:
            return None
        found = ctypes.POINTER(Credential)()
        if not self._api.CredReadW(self.prefix + name, GENERIC, 0, ctypes.byref(found)):
            return None if ctypes.get_last_error() == NOT_FOUND else self._fail()
        try:
            item = found.contents
            return json.loads(ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize))
        finally:
            self._api.CredFree(found)

    def write(self, name, values):
        if not self.ready:
            raise RuntimeError("Saving LinkedIn keys needs Windows. Use Copy on this computer.")
        raw = json.dumps(values).encode()
        item = Credential(Type=GENERIC, TargetName=self.prefix + name, UserName="bellproof",
                          CredentialBlobSize=len(raw), Persist=THIS_COMPUTER,
                          CredentialBlob=ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                                                     ctypes.POINTER(ctypes.c_char)))
        if not self._api.CredWriteW(ctypes.byref(item), 0):
            self._fail()

    def delete(self, name):
        if self.ready and not self._api.CredDeleteW(self.prefix + name, GENERIC, 0):
            if ctypes.get_last_error() != NOT_FOUND:
                self._fail()
