"""Windows 单写者加密账本。"""

import os
import json
import msvcrt
import tempfile
from contextlib import contextmanager
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from ledger import empty

MAGIC = b"Finora01"


def cipher(password, salt):
    """用随机盐和口令导出本地密钥。"""
    if len(password) < 12:
        raise ValueError("口令至少 12 个字符")
    return AESGCM(
        Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())
    )


def decrypt(blob, password):
    """认证版本与密文后返回账本及写回密钥。"""
    if blob[:8] != MAGIC:
        raise ValueError("未知账本版本")
    key = cipher(password, blob[8:24])
    return json.loads(key.decrypt(blob[24:36], blob[36:], blob[:24])), key


@contextmanager
def transaction(path, password, create=False, restore=None):
    """独占读改写，失败不提交，恢复时撤销旧设备。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if create:
            if path.exists():
                raise FileExistsError
            db = empty() if not restore else decrypt(restore.read_bytes(), password)[0]
            db["device"] = None
            db["sync"] = None
            header = MAGIC + os.urandom(16)
            key = cipher(password, header[8:])
        else:
            blob = path.read_bytes()
            header = blob[:24]
            db, key = decrypt(blob, password)
        original = json.dumps(db)
        yield db
        data = json.dumps(db)
        if create or data != original:
            nonce = os.urandom(12)
            encrypted = header + nonce + key.encrypt(nonce, data.encode(), header)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, path)
