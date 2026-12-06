"""Bound, short-lived approval for destructive plans."""

from dataclasses import dataclass
import hmac
import secrets
from threading import Lock
import time
from uuid import uuid4

from .safety import Blocked
from .state import encode


APPROVAL_SECONDS = 300
MAX_ATTEMPTS = 5


@dataclass
class Challenge:
    id: str
    digest: bytes
    deadline: float
    attempts: int = 0


class Approvals:
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.secret = secrets.token_bytes(32)
        self.lock = Lock()
        self.challenges = {}

    def signature(self, binding, id, code):
        return hmac.digest(self.secret, encode([*binding, id, code]).encode("utf-8"), "sha256")

    def issue(self, binding, *, reviewed):
        if not reviewed:
            raise Blocked("review_required")
        with self.lock:
            now = self.clock()
            self.challenges = {
                key: value for key, value in self.challenges.items() if value.deadline > now
            }
            if len(self.challenges) >= 100 and binding not in self.challenges:
                raise Blocked("busy")
            id = str(uuid4())
            code = f"{secrets.randbelow(1_000_000):06d}"
            self.challenges[binding] = Challenge(
                id, self.signature(binding, id, code), now + APPROVAL_SECONDS,
            )
            return {"id": id, "code": code, "expires_in": APPROVAL_SECONDS}

    def consume(self, binding, id, code):
        with self.lock:
            challenge = self.challenges.get(binding)
            if challenge is None or challenge.id != id:
                raise Blocked("invalid_code")
            if self.clock() >= challenge.deadline:
                del self.challenges[binding]
                raise Blocked("expired_code")
            challenge.attempts += 1
            if not hmac.compare_digest(challenge.digest, self.signature(binding, id, code)):
                if challenge.attempts >= MAX_ATTEMPTS:
                    del self.challenges[binding]
                raise Blocked("invalid_code")
            del self.challenges[binding]
