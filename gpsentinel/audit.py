"""Audit log (M6): who approved what, when.

Each entry carries the fingerprint of the one before it, so changing or deleting an old entry breaks
the chain and verify() reports it. Patients appear only as fingerprints (a one-way scramble of the
reference with a random salt kept in memory), never by name, as in VirtualMDT-Rx.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date
from typing import List


class AuditLog:
    def __init__(self, salt: str | None = None):
        self.salt = salt or secrets.token_hex(16)
        self.entries: List[dict] = []

    def fingerprint(self, ref: str) -> str:
        return hashlib.sha256((self.salt + ref).encode()).hexdigest()[:12]

    def add(self, when: date, actor: str, action: str, detail: str = "", ref: str | None = None) -> dict:
        prev = self.entries[-1]["hash"] if self.entries else "0" * 64
        e = dict(n=len(self.entries) + 1, when=str(when), actor=actor, action=action,
                 patient=self.fingerprint(ref) if ref else "", detail=detail, prev=prev)
        e["hash"] = hashlib.sha256(json.dumps({k: e[k] for k in e if k != "hash"}, sort_keys=True).encode()).hexdigest()
        self.entries.append(e)
        return e

    def verify(self) -> bool:
        prev = "0" * 64
        for e in self.entries:
            if e["prev"] != prev:
                return False
            if hashlib.sha256(json.dumps({k: e[k] for k in e if k != "hash"}, sort_keys=True).encode()).hexdigest() != e["hash"]:
                return False
            prev = e["hash"]
        return True
