"""RS256 signing keys and JWKS publication."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from .config import Settings


@dataclass(frozen=True)
class SigningKeys:
    kid: str
    private_pem: str
    public_pem: str

    def jwks(self) -> dict:
        pub = serialization.load_pem_public_key(self.public_pem.encode())
        jwk = json.loads(RSAAlgorithm.to_jwk(pub))
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [jwk]}


def _from_private(kid: str, pem: str) -> SigningKeys:
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return SigningKeys(kid, pem, pub)


def load_or_create_keys(settings: Settings) -> SigningKeys:
    if settings.jwt_private_key:
        return _from_private(settings.jwt_kid, settings.jwt_private_key.replace("\\n", "\n"))
    if settings.environment in ("staging", "prod"):
        raise RuntimeError("JWT_PRIVATE_KEY must be provided from the secret store in staging/prod")
    path = Path(settings.jwt_key_file)
    if path.exists():
        return _from_private(settings.jwt_kid, path.read_text(encoding="utf-8"))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    if settings.environment != "test":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(pem, encoding="utf-8")
        os.chmod(path, 0o600)
    return _from_private(settings.jwt_kid, pem)
