"""macOS: :func:`secrets_store.protect` and ``unprotect`` with a key kept in the login Keychain.

The counterpart of Windows DPAPI and of :mod:`linux_secrets`: a random 256-bit key lives in the Keychain (a generic
password, unlocked when you log in), and ``secrets.bin`` is encrypted with it (AES-256-GCM, the same format as on
Linux). Another user of the Mac, or someone with only the file, can't read it. The Keychain is reached through
macOS's own ``security`` tool, so the item is ``security``'s: any program running as the same user can read it without
an "allow access" question (the same level as DPAPI on Windows). The key goes to it on its standard input, never on a
command line other programs could see. Without a Keychain (a session with
none unlocked) nothing is stored: an ``OSError`` says why, and the password is asked for again next time.
"""

from __future__ import annotations

import base64
import functools
import os
import subprocess

from .i18n import t
from .linux_secrets import MAGIC, KeyUnusable, _decode

SERVICE = "IEUStudia"
ACCOUNT = "secrets-key"
_LABEL = SERVICE                                  # the name the item has in Keychain Access
_NOT_FOUND = 44                                   # security's exit code for "The specified item could not be found"


def _security(args: list[str], stdin: str = "") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["security", *args], input=stdin, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(t("The login Keychain couldn't keep IEUStudia's sign-in safe ({error}).", error=exc)) from exc


@functools.lru_cache(maxsize=1)
def _key() -> bytes:
    """The key from the Keychain, made and stored there the first time. An item that is there but can't be used is
    never replaced: what it encrypted (the sign-in, ChatGPT's) would be lost for good."""
    found = _security(["find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"])
    if found.returncode == 0:
        key = _decode(found.stdout.strip().encode("ascii", "replace"))
        if key is None:
            raise KeyUnusable(t("The Keychain has a key for IEUStudia that it can't use. Remove \"{label}\" in "
                                "Keychain Access, then sign in again.", label=_LABEL))
        return key
    if found.returncode != _NOT_FOUND:
        raise OSError(t("The login Keychain couldn't keep IEUStudia's sign-in safe ({error}).",
                        error=(found.stderr or "").strip() or found.returncode))
    key = os.urandom(32)
    made = _security(["-i"], stdin=f"add-generic-password -s {SERVICE} -a {ACCOUNT} "
                                   f"-w {base64.b64encode(key).decode('ascii')}\n")
    back = _security(["find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"])
    if back.returncode != 0 or _decode(back.stdout.strip().encode("ascii", "replace")) != key:
        raise OSError(t("The login Keychain couldn't keep IEUStudia's sign-in safe ({error}).",
                        error=(made.stderr or back.stderr or "").strip() or back.returncode))
    return key


def protect(data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(_key()).encrypt(nonce, data, MAGIC)


def unprotect(data: bytes) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not data.startswith(MAGIC) or len(data) < len(MAGIC) + 12 + 16:
        raise OSError("not a file IEUStudia encrypted on this Mac")
    nonce, body = data[len(MAGIC):len(MAGIC) + 12], data[len(MAGIC) + 12:]
    try:
        return AESGCM(_key()).decrypt(nonce, body, MAGIC)
    except InvalidTag as exc:
        raise OSError("the Keychain's key doesn't open this file (another user's, or the key was removed)") from exc
