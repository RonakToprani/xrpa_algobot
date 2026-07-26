"""
AES-256 (Fernet) encrypted key storage.
Seed phrases never touch disk in plaintext.
"""

import os
import base64
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode()))


def save_seed(seed: str, path: str, passphrase: str) -> None:
    """Encrypt seed with passphrase and write to path. Salt prepended to file."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    key = _derive_key(passphrase, salt)
    token = Fernet(key).encrypt(seed.encode())
    with open(path, "wb") as f:
        f.write(salt + token)
    os.chmod(path, 0o600)


def load_seed(path: str, passphrase: str) -> str:
    """Decrypt seed from encrypted keystore file."""
    with open(path, "rb") as f:
        data = f.read()
    salt = data[:16]
    token = data[16:]
    key = _derive_key(passphrase, salt)
    return Fernet(key).decrypt(token).decode()
