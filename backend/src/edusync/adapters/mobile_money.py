"""The Mobile Money company: closed, sandbox (nothing leaves the server) or live by HTTPS; and the signature of its messages."""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from edusync.modules.subscriptions.domain.mobile_money import Initiation, PaymentProviderUnavailable, PaymentRequest, provider_status
from edusync.modules.subscriptions.ports.mobile_money import MobileMoney


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, supplied: str | None) -> bool:
    if not secret or not supplied:
        return False
    clean = supplied.removeprefix("sha256=").strip().lower()
    return hmac.compare_digest(sign_payload(secret, body), clean)


def _payload(request: PaymentRequest, callback_url: str) -> bytes:
    return json.dumps({"reference": request.payment_reference, "phone": request.phone, "amount": format(request.amount, "f"),
                       "currency": request.currency, "callback_url": callback_url}, separators=(",", ":")).encode()


class ClosedMobileMoney:
    def ask(self, request: PaymentRequest) -> Initiation:
        raise PaymentProviderUnavailable("Le paiement Mobile Money n’est pas encore activé pour cette installation")


@dataclass(frozen=True, slots=True)
class SandboxMobileMoney:
    callback_url: str

    def ask(self, request: PaymentRequest) -> Initiation:
        digest = hashlib.sha256(_payload(request, self.callback_url)).hexdigest()
        return Initiation(f"SANDBOX-{digest[:20].upper()}", "PENDING", digest)


@dataclass(frozen=True, slots=True)
class HttpMobileMoney:
    base: str
    api_key: str
    callback_url: str
    timeout: float

    def ask(self, request: PaymentRequest) -> Initiation:
        if not self.base.startswith("https://") or not self.api_key:
            raise PaymentProviderUnavailable("Configuration du fournisseur Mobile Money incomplète")
        call = Request(self.base.rstrip("/") + "/payments", data=_payload(request, self.callback_url), method="POST",
                       headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                                "Idempotency-Key": request.payment_reference})
        try:
            with urlopen(call, timeout=self.timeout) as response:  # noqa: S310 — HTTPS checked
                raw = response.read(131072)
        except (HTTPError, URLError, TimeoutError) as exc:
            raise PaymentProviderUnavailable("Le fournisseur Mobile Money est momentanément indisponible") from exc
        try:
            result = json.loads(raw)
            return Initiation(str(result["provider_reference"]), provider_status(str(result.get("status", "PENDING"))),
                              hashlib.sha256(raw).hexdigest())
        except (KeyError, TypeError, ValueError) as exc:
            raise PaymentProviderUnavailable("Réponse invalide du fournisseur Mobile Money") from exc


def mobile_money(settings) -> MobileMoney:
    mode = (settings.mobile_money_mode or "disabled").lower()
    if mode == "disabled":
        return ClosedMobileMoney()
    if mode == "sandbox":
        return SandboxMobileMoney(settings.mobile_money_callback_url)
    return HttpMobileMoney(settings.mobile_money_api_base, settings.mobile_money_api_key, settings.mobile_money_callback_url,
                           settings.mobile_money_timeout_seconds)
