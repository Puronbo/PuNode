import hashlib
import json
import os
import ssl
import datetime

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization, hashes

from config import STORAGE_IDENTITY_FILE as IDENTITY_FILE


class NodeKey:
    def __init__(self, private_key: Ed25519PrivateKey):
        self._private_key = private_key

    @classmethod
    def generate(cls) -> "NodeKey":
        return cls(Ed25519PrivateKey.generate())

    @property
    def public_key_bytes(self) -> bytes:
        return self._private_key.public_key().public_bytes_raw()

    @property
    def node_id(self) -> int:
        h = hashlib.sha256(self.public_key_bytes).digest()[:20]
        return int.from_bytes(h, "big")

    def sign(self, data: bytes) -> str:
        return self._private_key.sign(data).hex()

    @staticmethod
    def verify(data: bytes, signature: str, pubkey_bytes: bytes) -> bool:
        try:
            pk = Ed25519PublicKey.from_public_bytes(pubkey_bytes)
            pk.verify(bytes.fromhex(signature), data)
            return True
        except Exception:
            return False

    def save(self):
        raw = self._private_key.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
        with open(IDENTITY_FILE, "w") as f:
            json.dump({"private_key_hex": raw.hex()}, f)

    @classmethod
    def load_or_create(cls) -> "NodeKey":
        if os.path.exists(IDENTITY_FILE):
            with open(IDENTITY_FILE) as f:
                data = json.load(f)
            raw = bytes.fromhex(data["private_key_hex"])
            return cls(Ed25519PrivateKey.from_private_bytes(raw))
        nk = cls.generate()
        nk.save()
        return nk


from config import STORAGE_TLS_CERT_FILE as TLS_CERT_FILE


def _generate_tls_cert(common_name: str) -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, common_name),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.utcnow())
        .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=3650))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return cert_pem, key_pem


def create_tls_context(server_side: bool, common_name: str = "") -> ssl.SSLContext:
    ctx = ssl.create_default_context(
        ssl.Purpose.CLIENT_AUTH if server_side else ssl.Purpose.SERVER_AUTH
    )
    if server_side:
        if not os.path.exists(TLS_CERT_FILE):
            cert_pem, key_pem = _generate_tls_cert(common_name)
            with open(TLS_CERT_FILE, "wb") as f:
                f.write(cert_pem + b"\n" + key_pem)
        ctx.load_cert_chain(TLS_CERT_FILE)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    else:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def make_node_id(pubkey_bytes: bytes) -> int:
    """Derive a 160-bit node ID from an Ed25519 public key."""
    h = hashlib.sha256(pubkey_bytes).digest()[:20]
    return int.from_bytes(h, "big")
