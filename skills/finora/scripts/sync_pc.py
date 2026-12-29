"""独立 Windows 同步程序，设备凭据仅存本地加密账本。"""

import argparse
import base64
import getpass
import hashlib
import http.client
import json
import logging
import logging.handlers
import msvcrt
import os
import secrets
import ssl
import sys
import threading
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import receiver
import win32crypt
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from ledger import ingest
from logon import startup, validate
from vault import transaction

LOCK_WAIT = (0.25, 0.5, 1, 2, 4)
LOG = logging.getLogger("finora.startup")


def configure_log(path):
    """只记录常驻启动阶段，按账本分开并限制为两份各 64 KiB。"""
    handler = logging.handlers.RotatingFileHandler(
        path.with_name(path.name + ".startup.log"),
        maxBytes=65536,
        backupCount=1,
        encoding="utf8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False


def acquire_instance(path, stack):
    """持有独立进程锁直到常驻入口退出，重复启动返回 False。"""
    handle = stack.enter_context(path.with_name(path.name + ".instance").open("a+b"))
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except PermissionError:
        return False
    return True


INTERVAL = 60
MAX_DELAY = 900


class RemoteError(Exception):
    """中继只暴露 HTTP 状态，不记录请求或响应内容。"""


def encode(data):
    """返回无填充的 URL 安全编码。"""
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def seal(key, aad, data):
    """使用系统随机 IV 和 AES-GCM 认证加密。"""
    iv = os.urandom(12)
    return encode(iv + AESGCM(key).encrypt(iv, data, aad.encode()))


def digest(value):
    """仅登记随机访问令牌的摘要。"""
    return hashlib.sha256(value.encode()).hexdigest()


def origin(url):
    """限定 HTTPS 根地址，不跟随重定向。"""
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.path not in ("", "/")
        or u.query
        or u.fragment
    ):
        raise ValueError("请输入 HTTPS 根地址")
    return "https://" + u.netloc.lower()


def request(url, op, token, data):
    """向指定中继提交一次限长请求，强制系统证书校验。"""
    conn = http.client.HTTPSConnection(
        urlsplit(origin(url)).netloc, timeout=15, context=ssl.create_default_context()
    )
    try:
        conn.request(
            "POST",
            "/" + op,
            json.dumps(data),
            {
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
                "Connection": "close",
            },
        )
        r = conn.getresponse()
        payload = r.read(600000)
        if r.status != 200:
            raise RemoteError(r.status)
        return json.loads(payload)
    finally:
        conn.close()


def pair(db, url, host, admin):
    """一次性领取凭据与封装密钥相互独立，只有前者发送到中继。"""
    if db["device"]:
        raise ValueError("先撤销旧设备")
    if host and (not receiver.local(host) or host.startswith("127.")):
        raise ValueError("请输入局域网 IPv4")
    url = origin(url)
    ticket, kek = os.urandom(16), os.urandom(16)
    pc, mobile = secrets.token_hex(32), secrets.token_hex(32)
    device, lan = secrets.token_hex(16), secrets.token_hex(16)
    data = secrets.token_hex(32)
    envelope = dict(id=device, token=mobile, key=data, host=host, lan=lan)
    box = seal(kek, "pair:" + url + ":" + ticket.hex(), json.dumps(envelope).encode())
    request(
        url,
        "register",
        admin,
        dict(
            id=device,
            pc=digest(pc),
            mobile=digest(mobile),
            ticket=digest(ticket.hex()),
            box=box,
        ),
    )
    db.update(
        storage="sqlite",
        sync=None,
        device=dict(
            key=lan,
            last=0,
            relay=dict(url=url, token=pc, id=device, key=data, host=host),
        ),
    )
    return encode(ticket + kek)


def poll(path, password, cfg):
    """认证消息和所属设备，原子写账成功后才返回端到端回执。"""
    items = request(cfg["url"], "pull", cfg["token"], {})["items"]
    key = bytes.fromhex(cfg["key"])
    rejected = 0
    for item in items:
        mid = item["mid"]
        tag = cfg["id"] + ":" + mid
        try:
            frame = base64.urlsafe_b64decode(item["body"] + "===")
            data = AESGCM(key).decrypt(
                frame[:12], frame[12:], ("event:" + tag).encode()
            )
        except (ValueError, InvalidTag):
            # 损坏的单条密文不签回执，也不能挡住同批合法事件。
            rejected += 1
            continue
        event = json.loads(data)
        if event["id"].replace("-", "") != mid:
            raise ValueError("事件标识不匹配")
        with transaction(path, password) as db:
            if (db["device"] or {}).get("relay") != cfg:
                raise ValueError("设备已撤销")
            before = len(db["events"])
            ingest(db, event, "通知")
            db["device"]["last"] += len(db["events"]) - before
            if len(db["events"]) > before:
                db["sync"] = datetime.now().isoformat()
        receipt = seal(key, "ack:" + tag, b"OK")
        request(cfg["url"], "ack", cfg["token"], dict(mid=mid, box=receipt))
    if rejected:
        raise InvalidTag
    return len(items)


def serve(path, password, cfg, once):
    """独立轮询和局域网接收，网络错误指数退避，设备变更后停止。"""
    delay = INTERVAL
    lan = None
    while True:
        try:
            with transaction(path, password) as db:
                if (db["device"] or {}).get("relay") != cfg:
                    return
            if cfg["host"] and not once and (lan is None or not lan.is_alive()):
                lan = threading.Thread(
                    target=receiver.listen,
                    args=(path, password, cfg["host"]),
                    daemon=True,
                )
                lan.start()
            count = poll(path, password, cfg)
            print("已确认", count, flush=True)
            if once:
                return
            delay = INTERVAL
            time.sleep(1 if count == 32 else INTERVAL)
        except (
            RemoteError,
            OSError,
            http.client.HTTPException,
            InvalidTag,
            ValueError,
        ) as e:
            if once:
                raise
            print("暂未同步", type(e).__name__, flush=True)
            time.sleep(delay)
            delay = min(MAX_DELAY, delay * 2)


def main(stack):
    """处理终端命令，stack 持有标准流和实例锁直到进程退出。"""
    if sys.stdout is None:
        sys.stdout = stack.enter_context(open(os.devnull, "w", encoding="utf8"))
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = stack.enter_context(open(os.devnull, "w", encoding="utf8"))
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "op",
        choices=[
            "pair",
            "run",
            "once",
            "revoke",
            "enable",
            "disable",
            "status",
            "check-task",
        ],
    )
    cli.add_argument(
        "--vault", type=Path, default=Path.home() / "Finora" / "book.vault"
    )
    cli.add_argument("--relay")
    cli.add_argument("--lan", default="")
    cli.add_argument("--background", action="store_true")
    a = cli.parse_args()
    path = a.vault.resolve()
    if a.op == "check-task":
        validate(path, Path(sys.executable))
        print("Task XML valid")
        return
    if a.op == "run":
        configure_log(path)
        LOG.info("start background=%d", a.background)
        if not acquire_instance(path, stack):
            LOG.info("duplicate")
            return
    if a.op == "disable":
        startup(path, None, False)
        return
    if a.background and a.op == "run":
        import ctypes

        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    if a.background:
        LOG.info("unlock")
        pw = win32crypt.CryptUnprotectData(
            path.with_name(path.name + ".dpapi").read_bytes(),
            str(path).encode(),
            None,
            None,
            1,
        )[1].decode()
    else:
        pw = os.environ.get("FINORA_PASSWORD") or getpass.getpass("账本口令 > ")
    if a.op == "pair":
        if not a.relay or not (sys.stdout.isatty() or os.getenv("FINORA_TEST")):
            raise ValueError("需在终端提供中继地址")
        admin = os.getenv("FINORA_ADMIN") or getpass.getpass("中继登记令牌 > ")
        with transaction(path, pw) as db:
            code = pair(db, a.relay, a.lan, admin)
        print(code)
        return
    LOG.info("open")
    with transaction(path, pw, lock_wait=LOCK_WAIT if a.op == "run" else ()) as db:
        cfg = (db["device"] or {}).get("relay")
        if not cfg:
            raise ValueError("请先配对")
        if a.op == "status":
            print(json.dumps(dict(received=db["device"]["last"], sync=db["sync"])))
            return
        if a.op == "enable":
            startup(path, pw, True)
            return
        if a.op == "revoke":
            try:
                request(cfg["url"], "revoke", cfg["token"], {})
            except RemoteError as error:
                # 定时任务会清除从未领取的过期设备，不能让它锁死本机配对。
                if error.args != (403,):
                    raise
                print("中继已不接受此凭据，仅解除本机绑定")
            db.update(device=None, sync=None)
            return
    LOG.info("ready")
    serve(path, pw, cfg, a.op == "once")
    LOG.info("stopped")


if __name__ == "__main__":
    with ExitStack() as stack:
        try:
            main(stack)
        except (Exception, KeyboardInterrupt) as err:
            if LOG.handlers:
                LOG.info(
                    "failed type=%s code=%s",
                    type(err).__name__,
                    getattr(err, "winerror", None) or getattr(err, "errno", None) or 0,
                )
            print(
                "同步停止 "
                + type(err).__name__
                + (" " + str(err) if isinstance(err, RemoteError) else ""),
                file=sys.stderr,
            )
            sys.exit(1)
