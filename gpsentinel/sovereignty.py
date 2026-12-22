"""M9: patient sovereignty. The patient decides who may use their information, and can see who looked.

Follows the author's five-pillar framework, Patient Sovereignty by Design: ethical principles, blockchain
transparency, human oversight, data governance and self-sovereign identity.

How it works, in plain words:
  * each patient holds their own digital key, so only they can sign a choice about their own data
  * every choice, and every time the surgery opens a record, becomes a signed entry linked to the one before
  * three parties each keep a full copy (patient, surgery, independent guardian); two of the three must agree
  * the chain holds no names, no references, no messages and no health details, only a random identity and a
    purpose. "Forget me" destroys the key and the link to the person, so what is left points to nobody
  * an emergency is never blocked by a privacy choice; that use is written on the chain for the patient to see

Honest limits: the three copies live inside this one program, so this demonstrates the method. It is not a real
network of separate organisations. Keys and choices last for this visit only.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from typing import Dict, List

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# purpose: (what the patient reads, on at the start?)
PURPOSES = {
    "checkins": ("Send me check-in messages. If off, the surgery phones me instead", True),
    "prescribing": ("Share my medicines question with the virtual team (VirtualMDT-Rx)", False),
    "social": ("Share my needs with social care or a charity", False),
    "research": ("Count my answers, without my name, in research", False),
}
GRANT, WITHDRAW, LOOKED, EMERGENCY, USED = "allowed", "stopped", "opened my record", "emergency use", "used with permission"
PATIENT_ACTIONS, SURGERY_ACTIONS = {GRANT, WITHDRAW}, {LOOKED, EMERGENCY, USED}
NODES = ["Patient", "Surgery", "Independent guardian"]


def _hash(entry: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in entry.items() if k != "hash"}, sort_keys=True).encode()).hexdigest()


def _signed_part(entry: dict) -> bytes:
    return json.dumps({k: v for k, v in entry.items() if k not in ("hash", "signature")}, sort_keys=True).encode()


def new_key() -> tuple[bytes, str]:
    k = Ed25519PrivateKey.generate()
    return k.private_bytes_raw(), k.public_key().public_bytes_raw().hex()


def valid(chain: List[dict], surgery: str) -> bool:
    """Every entry must link to the one before, match its own fingerprint, and be signed by someone allowed to make it."""
    prev = "0" * 64
    for i, e in enumerate(chain):
        try:
            if e["n"] != i or e["prev"] != prev or e["hash"] != _hash(e) or e["purpose"] not in {*PURPOSES, "care", "emergency"}:
                return False
            signer = e["who"] if e["action"] in PATIENT_ACTIONS else surgery if e["action"] in SURGERY_ACTIONS else ""
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(signer)).verify(bytes.fromhex(e["signature"]), _signed_part(e))
        except (InvalidSignature, ValueError, KeyError, TypeError):
            return False
        prev = e["hash"]
    return True


@dataclass
class ConsentChain:
    copies: Dict[str, List[dict]] = field(default_factory=lambda: {n: [] for n in NODES})
    wallets: Dict[str, tuple] = field(default_factory=dict)      # off the chain: reference -> (private key, public identity)
    forgotten: set = field(default_factory=set)

    def __post_init__(self):
        self._surgery_key, self.surgery = new_key()

    def identity(self, ref: str) -> str:
        if ref not in self.wallets:
            self.wallets[ref] = new_key()
        return self.wallets[ref][1]

    # -------------------------------------------------------------- the agreed copy
    def _agreed(self) -> List[dict]:
        """The longest valid chain that at least two of the three parties hold."""
        good = [c for c in self.copies.values() if valid(c, self.surgery)]
        for c in sorted(good, key=len, reverse=True):
            if sum(c == other for other in good) >= 2:
                return c
        raise RuntimeError("fewer than two matching copies: stop and investigate")

    def check(self) -> Dict[str, bool]:
        agreed = self._agreed()
        return {n: c == agreed for n, c in self.copies.items()}

    def repair(self) -> List[str]:
        """Replace any wrong copy with the one the others agree on. Returns whose copy was wrong."""
        agreed, bad = self._agreed(), [n for n, ok in self.check().items() if not ok]
        for n in bad:
            self.copies[n] = copy.deepcopy(agreed)
        return bad

    # -------------------------------------------------------------- adding an entry
    def _add(self, who: str, action: str, purpose: str, key: bytes) -> bool:
        try:
            chain = self._agreed()
        except RuntimeError:            # a broken chain must never stop the emergency reply; the caller logs the failure
            return False
        e = dict(n=len(chain), when=datetime.now(timezone.utc).isoformat(timespec="seconds"), who=who, action=action, purpose=purpose,
                 prev=chain[-1]["hash"] if chain else "0" * 64)
        e["signature"] = Ed25519PrivateKey.from_private_bytes(key).sign(_signed_part(e)).hex()
        e["hash"] = _hash(e)
        votes = [n for n in NODES if self.copies[n] == chain and valid([*chain, e], self.surgery)]
        if len(votes) < 2:
            return False
        for n in votes:
            self.copies[n].append(dict(e))
        return True

    def choose(self, ref: str, purpose: str, allow: bool, key: bytes | None = None) -> bool:
        """The patient signs a choice. A signature made with any other key is refused."""
        if purpose not in PURPOSES or ref in self.forgotten:
            return False
        who = self.identity(ref)
        if self.allowed(ref, purpose) == allow:
            return True
        return self._add(who, GRANT if allow else WITHDRAW, purpose, key or self.wallets[ref][0])

    def record_use(self, ref: str, action: str, purpose: str = "care") -> bool:
        if ref in self.forgotten and action != EMERGENCY:
            return False
        return self._add(self.identity(ref), action, purpose, self._surgery_key)

    # -------------------------------------------------------------- reading
    def allowed(self, ref: str, purpose: str) -> bool:
        if ref in self.forgotten:
            return False
        try:
            agreed = self._agreed()
        except RuntimeError:            # when the record cannot be trusted, the safe answer is "not allowed"
            return False
        state = PURPOSES[purpose][1]
        if ref in self.wallets:
            who = self.wallets[ref][1]
            for e in agreed:
                if e["who"] == who and e["purpose"] == purpose and e["action"] in PATIENT_ACTIONS:
                    state = e["action"] == GRANT
        return state

    def history(self, ref: str) -> List[dict]:
        return [e for e in self._agreed() if ref in self.wallets and e["who"] == self.wallets[ref][1]]

    def forget(self, ref: str) -> None:
        """Destroy the key and the link to the person. Entries stay on the chain but no longer point to anyone."""
        self.wallets.pop(ref, None)
        self.forgotten.add(ref)

    # -------------------------------------------------------------- for the attack demo
    def tamper(self, node: str = "Surgery") -> bool:
        """A clever cheat: change an entry in one copy AND recalculate every later fingerprint so the links look right."""
        c = self.copies[node]
        if not c:
            return False
        e = c[-1]
        e["action"] = {GRANT: WITHDRAW, WITHDRAW: GRANT}.get(e["action"], USED if e["action"] == LOOKED else LOOKED)
        e["hash"] = _hash(e)
        return True


def picture(chain: ConsentChain, ref: str) -> str:
    """The patient's own entries as linked blocks, newest first, and the state of the three copies."""
    try:
        state = chain.check()
    except RuntimeError as err:
        return f"<div class='gs-warn'>⚠️ {escape(str(err))}</div>"
    copies = "".join(f'<div style="--v:{"#30A46C" if ok else "#E5484D"}"><b style="font-size:18px">{"✓" if ok else "✗"} {n}</b>{"copy matches" if ok else "COPY DOES NOT MATCH"}</div>' for n, ok in state.items())
    blocks = []
    for e in chain.history(ref)[::-1][:8]:
        what = PURPOSES[e["purpose"]][0].split(". ")[0] if e["purpose"] in PURPOSES else {"care": "for my care", "emergency": "possible emergency"}[e["purpose"]]
        by = "Me" if e["action"] in PATIENT_ACTIONS else "Surgery"
        blocks.append(f'<div class="bc"><b>{by}: {e["action"]}</b><span>{escape(what)}</span><small>{e["when"][11:16]} UTC · block {e["n"]} · {e["hash"][:10]}… links to {e["prev"][:10]}…</small></div>')
    from .checkins import CSS
    return CSS + """<style>.bc{background:#fff;border:2px solid #2E75B6;border-radius:12px;padding:10px 14px;margin:0 0 18px;position:relative;box-shadow:5px 5px 0 #9FB3C8}
.bc span,.bc small{display:block}.bc small{font-size:13px;overflow-wrap:anywhere}.bc:not(:last-child)::after{content:"";position:absolute;left:50%;bottom:-20px;height:18px;border-left:4px dotted #2E75B6}</style>""" + \
        f'<div class="ck"><div class="ck-nums" style="margin-bottom:14px">{copies}</div>{"".join(blocks) or "<div class=ck-case style=--v:#9FB3C8>No entries yet. Change a choice, or open this patient on the surgery screen.</div>"}</div>'
