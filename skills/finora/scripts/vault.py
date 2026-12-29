"""Windows 单写者加密账本。"""

import os
import errno
import time
import json
import msvcrt
import tempfile
import sqlite3
from pathlib import Path
from contextlib import closing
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


SQLITE = b"SQLite format 3\x00"


def read_blob(path):
    """识别既有密文或 SQLite 容器，只读取密文列。"""
    with path.open("rb") as f:
        if f.read(16) != SQLITE:
            f.seek(0)
            return f.read()
    with closing(sqlite3.connect(path)) as con:
        return con.execute("SELECT payload FROM vault WHERE id=1").fetchone()[0]


def write_sqlite(path, encrypted):
    """锁内原子替换独立 SQLite 密文容器，绝不向临时库写入明文。"""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with closing(sqlite3.connect(name)) as con:
            con.execute(
                "CREATE TABLE vault(id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL)"
            )
            con.execute("INSERT INTO vault VALUES(1,?)", (encrypted,))
            con.commit()
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


@contextmanager
def transaction(path, password, create=False, restore=None, lock_wait=()):
    """独占读改写，失败不提交，恢复时撤销旧设备。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as lock:
        # 只重试字节锁冲突，打开文件失败、密码错误和数据损坏均直接上报。
        for attempt in range(len(lock_wait) + 1):
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except PermissionError as error:
                if error.errno != errno.EACCES or attempt == len(lock_wait):
                    raise
                time.sleep(lock_wait[attempt])
        if create:
            if path.exists():
                raise FileExistsError
            db = empty() if not restore else decrypt(read_blob(restore), password)[0]
            db["device"] = None
            db["sync"] = None
            header = MAGIC + os.urandom(16)
            key = cipher(password, header[8:])
        else:
            blob = read_blob(path)
            header = blob[:24]
            db, key = decrypt(blob, password)
        original = json.dumps(db)
        yield db
        data = json.dumps(db)
        if create or data != original:
            nonce = os.urandom(12)
            encrypted = header + nonce + key.encrypt(nonce, data.encode(), header)
            if db.get("storage") == "sqlite":
                write_sqlite(path, encrypted)
                return
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, path)
