"""PIN de autorização nos testes OFFLINE: hash rápido e o corpo que o caixa envia."""
from passlib.hash import bcrypt

from _offline_app import server  # noqa: F401  (importa o app antes de autorizacao)
import autorizacao

PIN = "482917"
COM_PIN = {"pin": PIN, "device_id": "aparelho-de-teste"}


def pin_hash(pin: str = PIN) -> str:
    return bcrypt.using(rounds=4).hash(autorizacao._digest(pin))
