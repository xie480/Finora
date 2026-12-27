"""只接受指定私网地址的单设备同步。"""

import ipaddress
import json
import os
import socket
from datetime import datetime
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from vault import transaction
from ledger import ingest

PORT = 38471
NETWORKS = [
    ipaddress.ip_network(n)
    for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]


def local(host):
    """只接受 IPv4 回环或 RFC1918 地址。"""
    return any(ipaddress.IPv4Address(host) in n for n in NETWORKS)


def receive(conn, path, password, key):
    """认证单个批次，挑战绑定回执，提交后才允许手机出队。"""
    challenge = os.urandom(32)
    conn.sendall(challenge)
    with conn.makefile("rb") as f:
        length = int.from_bytes(f.read(4), "big")
        if not 28 <= length <= 65536:
            raise ValueError
        frame = f.read(length)
    aes = AESGCM(bytes.fromhex(key))
    payload = aes.decrypt(frame[:12], frame[12:], b"send" + challenge)
    batch = json.loads(payload)
    if not isinstance(batch, list) or len(batch) > 32:
        raise ValueError
    with transaction(path, password) as db:
        if not db["device"] or db["device"]["key"] != key:
            raise ValueError
        before = len(db["events"])
        for item in batch:
            ingest(db, item, "通知")
        db["device"]["last"] += len(db["events"]) - before
        db["sync"] = datetime.now().isoformat()
    nonce = os.urandom(12)
    conn.sendall(nonce + aes.encrypt(nonce, b"OK", b"ack" + challenge + frame[:12]))


def listen(path, password, host):
    """前台监听，拒绝公网地址和认证失败的连接。"""
    if not local(host):
        raise ValueError("请选择本机私网 IPv4")
    with transaction(path, password) as db:
        if not db["device"]:
            raise ValueError("请先配对")
        key = db["device"]["key"]
    with socket.socket() as server:
        server.bind((host, PORT))
        server.listen(4)
        print("正在接收", host, PORT, flush=True)
        while True:
            conn, addr = server.accept()
            with conn:
                if not local(addr[0]):
                    continue
                conn.settimeout(6)
                try:
                    receive(conn, path, password, key)
                except (
                    InvalidTag,
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    OSError,
                ):
                    print("本次未确认，请检查配对和账本状态", flush=True)
