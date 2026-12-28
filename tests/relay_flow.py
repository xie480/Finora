"""隔离 HTTPS、Miniflare D1、JVM 和已打包 Windows 程序的互操作验收。"""

import os
import subprocess
import sys
import tempfile
import json
import secrets
import time
import uuid
import ipaddress
from pathlib import Path
from datetime import datetime, timezone, timedelta, date
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(os.environ.get("FINORA_BUILD", r"D:\Codex\Finora\v2"))
EXE = BASE / "windows/dist/FinoraSync/FinoraSync.exe"
JAR = BASE / "json.jar"
CLI = ROOT / "skills/finora/scripts/finora.py"


def cert(tmp):
    """生成仅对回环地址有效的短期证书，不修改系统信任库。"""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    data = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            False,
        )
        .sign(key, hashes.SHA256())
    )
    (tmp / "cert.pem").write_bytes(data.public_bytes(serialization.Encoding.PEM))
    (tmp / "key.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    subprocess.run(
        [
            "keytool",
            "-importcert",
            "-file",
            str(tmp / "cert.pem"),
            "-keystore",
            str(tmp / "trust"),
            "-storepass",
            "changeit",
            "-noprompt",
        ],
        check=True,
    )


def test(tmp):
    """验证迁移、一次性领取、重放、离线回执、解绑和恢复。"""
    cert(tmp)
    admin = secrets.token_hex(32)
    env = dict(
        os.environ,
        FINORA_TEST="1",
        FINORA_ADMIN=admin,
        FINORA_PASSWORD=secrets.token_hex(24),
        SSL_CERT_FILE=str(tmp / "cert.pem"),
        PYTHONUTF8="1",
    )
    vault = tmp / "test.vault"

    def call(args, body={}, fail=False):
        """只通过管道传递本次随机凭据，失败检查程序返回码。"""
        r = subprocess.run(
            args,
            input=json.dumps(body).encode(),
            capture_output=True,
            timeout=35,
            env=env,
        )
        if bool(r.returncode) != fail:
            raise RuntimeError(
                str(args[0]) + " " + r.stderr.decode("utf8", "replace")[:450]
            )
        return r.stdout.decode("utf8").strip()

    def cli(op, body={}, *args):
        """调用用户账本入口。"""
        return json.loads(
            call([sys.executable, "-B", CLI, op, "--vault", vault, *args], body)
        )

    def pc(op, *args, fail=False):
        """调用打包程序，使用隔离账本。"""
        return call([EXE, op, "--vault", vault, *args], fail=fail)

    def java(body, fail=False):
        """以生产 Java 类走 HTTPS。"""
        return call(
            [
                "java",
                "-Dfile.encoding=UTF-8",
                "-Djavax.net.ssl.trustStore=" + str(tmp / "trust"),
                "-Djavax.net.ssl.trustStorePassword=changeit",
                "-cp",
                str(tmp) + ";" + str(JAR),
                "local.finora.CloudProbe",
            ],
            body,
            fail,
        )

    subprocess.run(
        [
            "javac",
            "-encoding",
            "UTF-8",
            "-cp",
            JAR,
            "-d",
            tmp,
            *[
                ROOT / "android" / (n + ".java")
                for n in ("Parser", "Wire", "Cloud", "Retry")
            ],
            ROOT / "tests/CloudProbe.java",
        ],
        check=True,
    )
    cli("init")
    cli(
        "account",
        dict(confirmed=True, date=str(date.today()), name="零钱", balance=100),
    )
    assert vault.read_bytes().startswith(b"Finora01")
    node = subprocess.Popen(
        ["node", "test.mjs"],
        cwd=ROOT / "relay",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=dict(
            os.environ,
            TEST_CERT=str(tmp / "cert.pem"),
            TEST_KEY=str(tmp / "key.pem"),
            TEST_ADMIN=admin,
        ),
    )
    try:
        line = node.stdout.readline().decode().strip()
        print(line, flush=True)
        assert line.startswith("D1 PASS https://127.0.0.1:")
        url = line.split()[-1].rstrip("/")
        pc("pair", "--relay", "http://127.0.0.1", fail=True)
        code = pc("pair", "--relay", url)
        assert vault.read_bytes().startswith(b"SQLite format 3")
        assert b"merchant" not in vault.read_bytes()
        claim = dict(url=url, code=code)
        cfg = json.loads(java(claim))
        java(claim, True)
        msg = dict(cfg=cfg, time=int(time.time() * 1000), id=str(uuid.uuid4()))
        assert java(dict(msg, lan=True)) == "false"
        assert java(msg) == "false"
        assert java(msg) == "false"
        assert cli("review", dict(all=True)) == []
        with subprocess.Popen(
            [EXE, "run", "--vault", vault], env=env, stdout=subprocess.PIPE
        ) as daemon:
            try:
                for _ in range(20):
                    time.sleep(0.5)
                    if java(msg) == "true":
                        break
                else:
                    raise AssertionError("后台未确认")
            finally:
                daemon.terminate()
        assert java(msg) == "true"
        assert json.loads(pc("status"))["received"] == 1
        pc("once")
        assert cli("report")["账户余额"]["零钱"] == 8770
        bad = dict(msg, cfg=dict(cfg, key=secrets.token_hex(32)))
        java(bad, True)
        java(dict(msg, cfg=dict(cfg, token=secrets.token_hex(32))), True)
        # 在同一账本切回直连重放相同事件，验证两条路径共同去重。
        with subprocess.Popen(
            [sys.executable, "-B", CLI, "listen", "--vault", vault],
            stdout=subprocess.PIPE,
            env=env,
        ) as lan:
            try:
                assert b"38471" in lan.stdout.readline()
                assert java(dict(msg, lan=True)) == "true"
            finally:
                lan.terminate()
        assert len(cli("review", dict(all=True))) == 1
        # 独立坏密文不能阻止其后的正常事件，坏记录不应被签收。
        corrupt = dict(bad, id=str(uuid.uuid4()))
        valid = dict(msg, id=str(uuid.uuid4()))
        assert java(corrupt) == "false"
        assert java(valid) == "false"
        pc("once", fail=True)
        assert java(dict(valid, age=15)) == "true"
        assert java(corrupt) == "false"
        assert len(cli("review", dict(all=True))) == 2
        backup = tmp / "copy.bak"
        cli("backup", {}, "--file", backup)
        # 在备份之后再入账 7.20 元。模拟 15 秒检查时电脑仍离线，迟到 306 秒时只查一次。
        second = dict(msg, id=str(uuid.uuid4()), second=True)
        assert java(second) == "false"
        assert java(dict(second, age=15)) == "false"
        pc("once", fail=True)  # 此前故意投递的损坏密文仍未签收。
        assert cli("report")["已发生"]["支出"] == 1950
        assert java(dict(second, age=306)) == "true"
        assert java(second) == "true"
        assert cli("report")["账户余额"]["零钱"] == 8050
        assert len(cli("review", dict(all=True))) == 3
        print("PASS simulated delayed ACK 306s, total 19.50, balance 80.50")
        pc("revoke")
        java(msg, True)
        vault = tmp / "restored.vault"
        cli("restore", {}, "--file", backup)
        assert not cli("status")["已生成配对码"]
        assert cli("report")["已发生"]["支出"] == 1230
        print(
            "PASS HTTPS Java -> D1 -> FinoraSync.exe -> Skill SQLite -> receipt, replay, revoke, restore"
        )
    finally:
        node.communicate(b"stop", timeout=15)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        test(Path(folder))
