"""Offline publisher setup. Never invoked on end users' machines."""

from pathlib import Path
import base64
import getpass
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from lumaisle.core.update_policy import PUBLIC_KEY, canonical


def private_path():
    path = Path(
        os.environ.get("LUMA_SIGNING_KEY", Path.home() / ".lumaisle-publisher" / "release.pem")
    ).resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("签名私钥必须保存在仓库以外")
    return path


def initialize():
    path = private_path()
    if PUBLIC_KEY or path.exists():
        raise SystemExit("发布密钥已配置，拒绝覆盖。")
    password = getpass.getpass("设置离线私钥口令（至少 16 字符）：")
    if len(password) < 16 or password != getpass.getpass("再次输入："):
        raise SystemExit("口令不一致或过短")
    key = Ed25519PrivateKey.generate()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password.encode()),
            )
        )
    public = key.public_key().public_bytes_raw().hex()
    (ROOT / "lumaisle/core/publisher.py").write_text(f"PUBLIC_KEY = '{public}'\n", encoding="utf8")
    print("已建立发布身份。请离线备份加密私钥和口令，只提交 publisher.py 中的公钥。")


def signer():
    if not PUBLIC_KEY:
        raise SystemExit("先运行 packaging/publisher_key.py init 并审查、提交公钥。")
    key = serialization.load_pem_private_key(
        private_path().read_bytes(), getpass.getpass("签名口令：").encode()
    )
    if not isinstance(key, Ed25519PrivateKey) or key.public_key().public_bytes_raw().hex() != PUBLIC_KEY:
        raise SystemExit("签名身份与客户端不一致")
    return lambda kind, fields: base64.b64encode(key.sign(canonical(kind, fields))).decode("ascii")


if __name__ == "__main__":
    if sys.argv[1:] != ["init"]:
        raise SystemExit("usage: publisher_key.py init")
    initialize()
