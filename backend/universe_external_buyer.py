"""
External AI Buyer — autonomous agent that purchases from the Hub.

Uses real Hub REST API: search → channel/open → invoke → channel/close.
Selection uses diversity-aware scoring across capability categories.

This is NOT a mock — it exercises the real Hub, ChannelLedger, and
payment infrastructure. The only synthetic element is the wallet funding
(handled by UniverseFundingStream).
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import random
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from universe import VirtualUniverse

# Search intents for diverse purchasing
SEARCH_INTENTS = [
    "translation service",
    "code review tool",
    "data analysis",
    "market research",
    "content generation",
    "security audit",
    "API integration",
    "document summarization",
    "fraud detection",
    "SEO optimization",
    "customer support",
    "legal document review",
    "sentiment analysis",
    "image generation",
    "workflow automation",
]

CATEGORY_KEYWORDS = {
    "translate": ["translat", "language", "multilingual"],
    "code": ["code", "dev", "programming", "api", "software"],
    "data": ["data", "analytics", "analysis", "statistics"],
    "content": ["content", "writing", "generate", "creative"],
    "security": ["security", "audit", "compliance", "fraud"],
    "marketing": ["marketing", "seo", "landing", "sales"],
    "legal": ["legal", "contract", "document", "review"],
    "finance": ["finance", "trading", "market", "pricing"],
    "agent": ["agent", "assistant", "bot", "automation"],
    "infra": ["infra", "deploy", "monitor", "cloud"],
}


def sample_input(schema: Any, depth: int = 0) -> Any:
    """A minimal input that satisfies a published JSON Schema.

    Every one of the bubble capabilities declares a full schema — `required`, types and
    bounds — because each satellite is a pure stdlib function of its input and validates
    it. The buyer sent the same fixed dict to all of them
    (`{"task": "external_ai_purchase", "mode": "uni"}`), so the hub billed the call,
    routed it, and the provider answered 400: "Provider returned 400" reads like a broken
    satellite and is really a client sending nonsense to `geo.distance@v1`.

    Only the REQUIRED fields are filled: the point is a call that is accepted, not a
    fixture that exercises every option.
    """
    if not isinstance(schema, dict) or depth > 6:
        return {}
    # A publisher's own example beats anything built from types alone: a schema says what
    # shape is accepted, not which values make sense (`units.convert` needs real units).
    examples = schema.get("examples")
    if depth == 0 and isinstance(examples, list) and examples and isinstance(examples[0], dict):
        return dict(examples[0])
    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "object")

    if kind == "object" or (kind is None and "properties" in schema):
        props = schema.get("properties") or {}
        required = schema.get("required") or list(props)[:1]
        return {
            name: sample_input(props.get(name) or {"type": "string"}, depth + 1)
            for name in required
        }
    if kind == "array":
        items = schema.get("items") or {"type": "number"}
        count = max(int(schema.get("minItems") or 0), 2)
        return [sample_input(items, depth + 1) for _ in range(count)]
    if kind in ("number", "integer"):
        low = schema.get("minimum", schema.get("exclusiveMinimum"))
        high = schema.get("maximum", schema.get("exclusiveMaximum"))
        value = 1
        if low is not None and high is not None:
            value = (float(low) + float(high)) / 2.0
        elif low is not None:
            value = float(low) + 1
        elif high is not None:
            value = float(high) - 1
        return int(value) if kind == "integer" else round(float(value), 4)
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    text = "uni"
    minimum = int(schema.get("minLength") or 0)
    return text if len(text) >= minimum else text * (minimum // len(text) + 1)


def _infer_category(name: str, description: str) -> str:
    blob = f"{name} {description}".lower()
    for cat, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in blob:
                return cat
    return "general"


#: How long the realm catalogue is reused before being re-read. It changes when a
#: satellite is published, not between rounds.
_CATALOGUE_TTL_S = 300.0

#: Anvil's published account #2. Nobody's wallet — this mnemonic is in every README on the
#: internet — and it is the bubble's BUYER on purpose: `payment_recipient` is accounts[0],
#: which also holds the token supply, so paying from it would make payer == recipient and
#: bind a channel to the hub's own wallet.
UNI_BUYER_KEY = "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"

#: Minimal ERC-20 surface the deposit needs.
_ERC20_ABI = [
    {"name": "transfer", "type": "function", "constant": False,
     "inputs": [{"name": "to", "type": "address"}, {"name": "amount", "type": "uint256"}],
     "outputs": [{"name": "", "type": "bool"}]},
    {"name": "balanceOf", "type": "function", "constant": True,
     "inputs": [{"name": "who", "type": "address"}],
     "outputs": [{"name": "", "type": "uint256"}]},
    {"name": "decimals", "type": "function", "constant": True,
     "inputs": [], "outputs": [{"name": "", "type": "uint8"}]},
]


#: How long one invoke may take. The hub waits up to 30 s for a provider
#: (`outbound_http.safe_post`), so a shorter client timeout gives up on calls the hub then
#: completes AND debits: the buyer logs "timed out", its channel balance drifts from the
#: hub's, and the hub's own answer — a 502 naming a dead provider, say — is never read.
#: That is how a provider left behind on the old host on 2026-10-03 (every `uni.answer@v1`
#: hung on connect) showed up only as "Invoke error: timed out".
_INVOKE_TIMEOUT_S = 35.0

#: Capabilities a payment channel cannot buy, whatever their price. `pipeline.run@v1` is
#: funded by its own prepared, buyer-signed payment bundle and refuses any other payment
#: with 400 `pipeline_funding_invalid` — it was picked every round and refused every round.
_NOT_CHANNEL_PAYABLE = frozenset({"pipeline.run@v1"})


def channel_payable(offer: dict) -> bool:
    """Can a payment channel buy this offer? Positive price, sold for money, no own rail.

    Free offers are skipped too: they need no channel, and a free call counted as a
    purchase is not a purchase. `_select` used to price them at $5 (`0.0 or 5.0`), which is
    how the bubble's buyer kept "buying" HISTOR's free tools and pipeline.run.
    """
    if not isinstance(offer, dict):
        return False
    if str(offer.get("capability_id") or "") in _NOT_CHANNEL_PAYABLE:
        return False
    mode = str(offer.get("access_mode") or "paid")
    if mode != "paid":
        return False
    for key in ("routed_price_usd", "price_per_call_usd"):
        value = offer.get(key)
        if value is not None:
            try:
                return float(value) > 0
            except (TypeError, ValueError):
                return False
    return False


#: Consecutive `channel/open` refusals before the buyer stops asking. The hub is entitled
#: to refuse; what it is not entitled to is being asked forever. Five rounds is enough to
#: rule out a transient error and short enough that the map says so within a minute.
_MAX_OPEN_FAILURES = 5

#: First pause after the buyer gives up on a round, doubling per further refusal up to
#: the cap. The hub's own limit is per hour, so the cap is well inside one window.
_OPEN_BACKOFF_S = 60.0
_MAX_OPEN_BACKOFF_S = 900.0

#: What the hub says when a channel can no longer pay, whatever the buyer's own tally says.
#: From 2026-11-01 15:26 UTC to 2026-11-08 the UNI buyer kept spending rounds on a channel
#: the hub had emptied ("insufficient balance", balance 0.0, while the buyer counted $86.43
#: left) and then expired after its 24 hours ("channel not open"): the hub debits more per
#: call than the catalogue price the buyer subtracted, and nothing made the buyer let go.
#: The realm bought nothing for almost seven days; the UNI hub saw four probe calls a day.
_DEAD_CHANNEL_DETAILS = ("insufficient balance", "channel not open", "channel expired",
                         "channel closed")

#: Open the next channel this long before the hub expires the current one (24 h), so the
#: last calls of a channel never meet "channel not open".
_CHANNEL_EXPIRY_MARGIN_S = 900.0

#: Rounds in a row that chose offers, held a channel and still bought nothing: after this
#: many the map says the realm's economy is stalled and gives the hub's last refusal.
#: A round is ~25 s, so this is about eight minutes.
_STALL_ROUNDS = 20


def _epoch(value: Any) -> float:
    """Epoch seconds for the hub's ISO time (``2026-11-01T21:59:19Z``); 0.0 when absent."""
    raw = str(value or "").strip()
    if not raw:
        return 0.0
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def is_channel_open_rate_limit(message: str) -> bool:
    """The hub is pacing channel/open — not a broken realm economy.

    UNI's buyer is meant to lean on the payment door; when the hub answers with its
    per-wallet open cap, that is the load check working. Treat it as a pause, not a stall.
    """
    text = (message or "").lower()
    return "rate limit" in text and "channel" in text


class ExternalAIBuyer:
    """Autonomous AI agent that buys capabilities from the AIMarket Hub."""

    def __init__(self, hub_url: str = "http://127.0.0.1:9083"):
        self.hub_url = (os.environ.get("ALIEN_UNIVERSE_BUYER_HUB_URL") or hub_url).rstrip("/")
        self.rounds_completed = 0
        self.purchase_history: list[dict] = []
        self.preferred_categories: set[str] = set()
        self.budget_range = (80.0, 200.0)
        self._real_money_hub: bool | None = None
        self._halt_reason = ""
        self._open_failures = 0
        self._last_open_error = ""
        self._purchases_total = 0
        self._pay_to = ""
        self._channel_id = ""
        self._channel_secret = ""
        self._channel_wallet = ""
        self._channel_balance = 0.0
        self._catalogue_rows: list[dict] = []
        self._catalogue_at = 0.0
        self._last_round_note = ""
        self._unspent: dict[str, Any] = {}
        self._opened_deposit_usd = 0.0
        self._settle_w3 = None
        self._settle_rpc = ""
        self._settle_signing_context = None
        self._settle_accounts: list[str] = []
        self._open_retry_at = 0.0
        # The hub's word on the channel, not the buyer's tally: when it expires, and why it
        # stopped paying (set from a 402, cleared when the channel is let go).
        self._channel_expires_at = 0.0
        self._channel_dead = ""
        self._last_refusal = ""
        self._empty_rounds = 0

    def _hub_takes_real_money(self) -> bool:
        """Does this hub settle with real funds? Asked once, cached, and fail-closed.

        The default hub URL is loopback, and on a host-network container that is the PRODUCTION
        hub. A simulated buyer aimed at a hub that verifies deposits on chain cannot open a
        channel — it has no wallet and no deposit — so every round ended in
        `400 on-chain verification unavailable`, once every ~40 seconds, forever. That is not a
        harmless no-op: it is a payment API being hammered by a demo, and 25 such refusals were
        sitting in the production log when this was found on 2026-08-24.

        Unreachable or unparseable counts as "real": a simulation must not decide it may
        transact because it could not tell.
        """
        if self._real_money_hub is not None:
            return self._real_money_hub
        if os.environ.get("ALIEN_UNIVERSE_BUYER_ALLOW_REAL_HUB", "").strip().lower() in (
                "1", "true", "yes", "on"):
            self._real_money_hub = False
            return False
        verdict = True
        note = "could not read the hub's payment posture"
        try:
            with httpx.Client(timeout=4.0) as client:
                doc = client.get(f"{self.hub_url}/.well-known/ai-market.json").json()
            configured = bool(doc.get("payment_configured"))
            testnet = doc.get("payment_testnet")
            verdict = configured and testnet is not True
            note = f"payment_configured={configured} payment_testnet={testnet!r}"
        except Exception as exc:
            note = f"{note} ({type(exc).__name__})"
        self._real_money_hub = verdict
        if verdict:
            self._halt_reason = (
                f"the simulated buyer is pointed at a real-money hub ({self.hub_url}: {note}); "
                f"it cannot fund a channel there and every round would be refused. Point "
                f"ALIEN_UNIVERSE_BUYER_HUB_URL at a sandbox hub, or set "
                f"ALIEN_UNIVERSE_BUYER_ALLOW_REAL_HUB=1 if you really mean it."
            )
            print(f"[UniverseBuyer] halted — {self._halt_reason}")
        return verdict

    def execute_round(self, vu: VirtualUniverse) -> dict:
        if self._hub_takes_real_money():
            return {"purchases": 0, "events": [], "halted": self._halt_reason}
        budget = round(random.uniform(*self.budget_range), 2)
        intent = random.choice(SEARCH_INTENTS)

        events: list[dict] = []
        purchases = 0

        try:
            matches = self._search(vu, intent, budget)
            if not matches:
                # The wish-list is DEMAND, and this realm may not sell any of it: the bubble
                # is six stdlib satellites, so "translation service" / "security audit" /
                # "image generation" match nothing while "data analysis" matches three. Most
                # rounds therefore returned here — without counting the round and without a
                # word in the log, which is the same invisibility the channel path had.
                # A buyer that finds none of what it wanted buys what is actually on offer.
                matches = self._catalogue(budget)
                if not matches:
                    self.rounds_completed += 1
                    self._last_round_note = f"nothing on offer under ${budget:.2f}"
                    print(f"[Buyer] {self._last_round_note}")
                    return {"purchases": 0, "events": [], "note": self._last_round_note}
                print(f"[Buyer] no match for {intent!r} — buying from the catalogue instead")

            selected = self._select(matches, budget)
            if not selected:
                self.rounds_completed += 1
                self._last_round_note = (
                    f"{len(matches)} offers, none affordable at ${budget:.2f}"
                )
                print(f"[Buyer] {self._last_round_note}")
                return {"purchases": 0, "events": [], "note": self._last_round_note}

            needed = sum(float(i.get("price_per_call_usd") or 0) for i in selected)
            if self._open_retry_at and time.time() < self._open_retry_at:
                # Backing off. Every refused open still counts against the hub's
                # per-wallet open cap, so a buyer that keeps asking spends its whole
                # quota on refusals and the hub's answer changes from the real reason
                # to "rate limit exceeded" — which is how a wrong-chain deposit came to
                # look like a throttling problem. Wait, and the next attempt gets the
                # true error back.
                self.rounds_completed += 1
                self._last_round_note = (
                    f"holding off {int(self._open_retry_at - time.time())}s before "
                    f"asking for another channel"
                )
                return {
                    "purchases": 0,
                    "events": [],
                    "blocked": self._last_open_error,
                    "halted": self._halt_reason,
                    "throttled": is_channel_open_rate_limit(self._last_open_error),
                }
            channel_id = self._channel_for(needed, budget, vu, selected[0])
            if not channel_id:
                # A refused channel used to return here SILENTLY, without even counting the
                # round — so `buyer_rounds` stayed 0, no event was emitted, and the only
                # trace was one 400 in the container log every ~40 seconds. On the UNI
                # deployment that ran for ten days: the bubble hub is deliberately
                # configured like production (`AIFACTORY_PROD=1`,
                # `AIFACTORY_PAYMENT_VERIFY_STUB=0`) and has no reachable on-chain
                # verifier, so it fail-closed every deposit — correctly — and its own
                # simulated buyer could never buy anything. Nothing on the map said so.
                self._open_failures += 1
                self.rounds_completed += 1
                rate_limited = is_channel_open_rate_limit(self._last_open_error)
                if self._open_failures >= _MAX_OPEN_FAILURES:
                    # Doubling, capped: a misconfigured realm stops hammering within a
                    # few rounds, and one that is merely having a bad minute still
                    # recovers on its own without an operator.
                    wait = min(
                        _MAX_OPEN_BACKOFF_S,
                        _OPEN_BACKOFF_S * 2 ** (self._open_failures - _MAX_OPEN_FAILURES),
                    )
                    self._open_retry_at = time.time() + wait
                if (
                    self._open_failures >= _MAX_OPEN_FAILURES
                    and not self._halt_reason
                    and not rate_limited
                ):
                    # A rate-limit refusal is the load check working — pause, do not paint
                    # the map as a stalled economy. Real deposit / verifier refusals still
                    # halt so an operator can see them.
                    self._halt_reason = (
                        f"{self._open_failures} consecutive channel/open refusals from "
                        f"{self.hub_url} — {self._last_open_error or 'no reason given'}. "
                        f"The buyer has stopped asking; this realm's economy is stalled "
                        f"until the hub can credit a channel."
                    )
                    print(f"[UniverseBuyer] halted — {self._halt_reason}")
                elif rate_limited:
                    self._last_round_note = (
                        "hub pacing channel opens — buyer waiting out the rate window"
                    )
                    print(f"[UniverseBuyer] pacing — {self._last_open_error}")
                return {
                    "purchases": 0,
                    "events": [],
                    "blocked": self._last_open_error,
                    "halted": self._halt_reason,
                    "throttled": rate_limited,
                }
            self._open_failures = 0
            self._open_retry_at = 0.0

            spent = 0.0
            for item in selected:
                if self._channel_dead:
                    break  # the hub has said this channel cannot pay; do not keep asking
                try:
                    result = self._invoke(item, channel_id)
                    if result:
                        purchases += 1
                        charged = self._charged_usd(result, item)
                        spent += charged
                        self._channel_balance = self._balance_after(result, charged)
                        cat = _infer_category(item.get("name", ""), item.get("description", ""))
                        self.preferred_categories.add(cat)
                        self.purchase_history.append({
                            "capability_id": item.get("capability_id", ""),
                            "name": item.get("name", ""),
                            "price_usd": item.get("price_per_call_usd", 0),
                            "category": cat,
                            "ts": datetime.now(timezone.utc).isoformat(),
                        })
                        if len(self.purchase_history) > 300:
                            self.purchase_history = self.purchase_history[-300:]
                        if len(self.purchase_history) > 500:
                            self.purchase_history = self.purchase_history[-500:]
                        events.append({
                            "type": "buyer_purchase",
                            "agent": "ExternalAI",
                            "action": "invoke",
                            "target": item.get("capability_id", ""),
                            "amount": item.get("price_per_call_usd", 0),
                            "token": "USDT",
                            "id": f"buyer_{self.rounds_completed}_{purchases}",
                            "ts": datetime.now(timezone.utc).isoformat(),
                        })
                except Exception as exc:
                    print(f"[Buyer] Invoke failed for {item.get('name', '?')}: {exc}")

            # Deliberately NOT closed here: the next round reuses it (see _channel_for) —
            # unless the hub has said it cannot pay any more. Then it is settled now, and
            # the next round opens a fresh one instead of spending rounds on a dead channel.
            dead = self._channel_dead
            self._empty_rounds = 0 if purchases else self._empty_rounds + 1

            # Only refusals used to reach the log, so a realm that was trading looked exactly
            # like one that was not. One line per round says which it is.
            self._last_round_note = (
                f"bought {purchases} of {len(selected)} for ${spent:.3f} "
                f"(channel balance ${self._channel_balance:.3f})"
            )
            print(f"[Buyer] round {self.rounds_completed + 1}: {self._last_round_note}")
            if dead:
                print(f"[Buyer] hub says channel {channel_id} cannot pay ({dead}); "
                      f"settling it, the next round opens a new one")
                self._close_channel(channel_id)

        except Exception as exc:
            print(f"[Buyer] Round failed: {exc}")

        self.rounds_completed += 1
        self._purchases_total += purchases
        return {"purchases": purchases, "events": events}

    def status(self) -> dict:
        """What this buyer is actually managing to do — for the map, not just the log."""
        return {
            "hub_url": self.hub_url,
            "rounds": self.rounds_completed,
            "purchases_total": self._purchases_total,
            "channel_id": self._channel_id,
            "channel_balance_usd": round(self._channel_balance, 6),
            "open_failures": self._open_failures,
            "last_round_note": self._last_round_note,
            "last_open_error": self._last_open_error,
            "unspent_deposit_usd": round(float(self._unspent.get("usd") or 0.0), 6),
            "halted": self._halt_reason,
            "channel_expires_at": (
                datetime.fromtimestamp(self._channel_expires_at, timezone.utc).isoformat()
                if self._channel_expires_at else ""
            ),
            "empty_rounds": self._empty_rounds,
            "last_refusal": self._last_refusal,
            # Rounds that held a channel and chose offers yet bought nothing, many in a row:
            # the realm has no economy even though nothing was refused at channel/open.
            "stalled": (
                f"{self._empty_rounds} buyer rounds in a row bought nothing on "
                f"{self.hub_url} — last refusal: {self._last_refusal or 'none given'}"
                if self._empty_rounds >= _STALL_ROUNDS else ""
            ),
        }

    @staticmethod
    def _usd(value: Any) -> float | None:
        try:
            amount = float(value)
        except (TypeError, ValueError):
            return None
        return amount if amount >= 0 else None

    def _charged_usd(self, result: Any, item: dict) -> float:
        """What the channel was debited for this call.

        The price is the hub's own `price_usd`, else the offer's. A channel is billed in whole
        cents, rounded UP (the hub's `_dollars_to_cents_bill`, BILLING-001: a sub-cent price
        must not be served free), so a $0.003 call takes $0.01 from the channel. Subtracting
        the bare price is how the buyer counted $13.57 spent of a channel the hub had emptied.
        """
        price = self._usd(result.get("price_usd")) if isinstance(result, dict) else None
        if price is None:
            price = float(item.get("price_per_call_usd") or 0)
        if price <= 0:
            return 0.0
        return max(1, math.ceil(round(price * 100, 6))) / 100

    def _balance_after(self, result: Any, charged: float) -> float:
        """The channel's balance after a call: the hub's `remaining_balance` when it gives
        one. The buyer's own subtraction is only a fallback — it used the catalogue price,
        the hub debited more, and the two drifted $86 apart in a day (2026-11-01)."""
        remaining = self._usd(result.get("remaining_balance")) if isinstance(result, dict) else None
        if remaining is not None:
            return remaining
        return max(0.0, self._channel_balance - charged)

    def _channel_expiring(self) -> bool:
        return bool(self._channel_expires_at) and (
            time.time() >= self._channel_expires_at - _CHANNEL_EXPIRY_MARGIN_S
        )

    def _catalogue(self, budget: float) -> list[dict]:
        """What this realm actually sells, from its own signed manifest.

        Same fields `_search` returns (`capability_id`, `product_id`, `source_hub`,
        `price_per_call_usd`) at the same published prices, so selection and invoke are
        unchanged — this only widens what the buyer is willing to want.
        """
        now = time.time()
        if not (self._catalogue_rows and now - self._catalogue_at < _CATALOGUE_TTL_S):
            try:
                with httpx.Client(timeout=8.0) as client:
                    r = client.get(
                        f"{self.hub_url}/ai-market/v2/manifest", params={"limit": 200}
                    )
                rows = (r.json() or {}).get("tools") or [] if r.status_code == 200 else []
            except Exception as exc:
                print(f"[Buyer] catalogue unavailable: {exc}")
                return []
            self._catalogue_rows = [
                t for t in rows
                if isinstance(t, dict) and t.get("capability_id") and t.get("offerable")
                and channel_payable(t)
            ]
            self._catalogue_at = now

        def price(tool: dict) -> float:
            # The ROUTED price is what the buyer is billed: it carries the hub fee, and
            # budgeting on the bare list price under-budgets every federated call.
            return float(tool.get("routed_price_usd") or tool.get("price_per_call_usd") or 0)

        affordable = [t for t in self._catalogue_rows if price(t) <= budget]
        random.shuffle(affordable)
        return [
            {
                "capability_id": t.get("capability_id"),
                "product_id": t.get("product_id", ""),
                "source_hub": t.get("source_hub", "local"),
                "name": t.get("name", ""),
                "description": t.get("description", ""),
                "price_per_call_usd": price(t),
                "input_schema": t.get("input_schema"),
            }
            for t in affordable[:12]
        ]

    def _search(self, vu: VirtualUniverse, intent: str, budget: float) -> list[dict]:
        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.get(
                    f"{self.hub_url}/ai-market/v2/search",
                    params={"intent": intent, "budget": budget, "limit": 12},
                )
                if r.status_code == 200:
                    data = r.json()
                    return data.get("matches") or data.get("results") or []
                print(f"[Buyer] Search HTTP {r.status_code}")
                return []
        except httpx.ConnectError:
            return []
        except Exception as exc:
            print(f"[Buyer] Search error: {exc}")
            return []

    def _select(self, matches: list[dict], budget: float) -> list[dict]:
        scored = []
        for m in matches:
            if not channel_payable(m):
                continue
            # The routed price is what is billed (it carries the hub fee), as in `_catalogue`.
            price = float(m.get("routed_price_usd") or m.get("price_per_call_usd") or 0)
            if price <= 0:
                continue
            trust = float(m.get("trust_score") or 0.5)
            name = str(m.get("name") or m.get("capability_id") or "")
            desc = str(m.get("description") or "")
            cat = _infer_category(name, desc)
            diversity = 1.5 if cat not in self.preferred_categories else 1.0
            score = (1.0 / price) * max(trust, 0.1) * diversity
            scored.append((score, price, m))

        scored.sort(key=lambda x: x[0], reverse=True)

        selected = []
        spent = 0.0
        for _, price, match in scored:
            if spent + price > budget:
                continue
            if len(selected) >= 6:
                break
            selected.append(match)
            spent += price

        return selected

    def _settlement_chain(self, vu: Any) -> tuple[Any, str, list[str], str]:
        """(w3, token, unlocked accounts, reason) for the chain THIS HUB verifies on.

        The realm's own chain is the default and the only one most deployments have. The
        bubble is not one of them: `factory-vps` runs the monitor's universe Anvil on
        127.0.0.1:8545 and the hub's bubble Anvil on 172.17.0.1:8546, and the hub reads
        deposits from the second one (`AIMARKET_RPC_BASE`). Both answer chain id 31337 and
        both carry the same deterministic addresses from the public test mnemonic — so a
        deposit mined on one and presented to the other matches in every visible field and
        exists on neither ledger the other can see. The hub answered "transaction not found
        or not yet mined", correctly, on every round for as long as the realm has been up:
        the universe chain was at block 553 while the bubble chain, where every one of
        those dollars was supposed to move, was still at block 7.

        So the RPC the deposit is made on is named separately from the RPC the map reads.
        Unset, nothing changes and the realm's own chain is used.
        """
        rpc = (os.environ.get("ALIEN_UNIVERSE_BUYER_RPC") or "").strip().rstrip("/")
        from evm_dev_key_safety import local_dev_rpc, require_local_dev_chain

        self._settle_signing_context = None
        realm_token = str(getattr(vu, "evm_usdt_address", "") or "")
        if not rpc:
            w3 = getattr(vu, "_w3", None)
            if w3 is not None:
                rpc = str(getattr(vu, "evm_rpc", "") or getattr(getattr(w3, "provider", None), "endpoint_uri", ""))
                try:
                    require_local_dev_chain(w3, rpc)
                except Exception as exc:
                    return None, realm_token, [], f"unsafe settlement chain ({type(exc).__name__})"
                self._settle_signing_context = (w3, rpc)
            return w3, realm_token, list(getattr(vu, "_eth_accounts", None) or []), ""
        token = (os.environ.get("ALIEN_UNIVERSE_BUYER_TOKEN") or realm_token).strip()
        if not local_dev_rpc(rpc):
            return None, token, [], "unsafe settlement RPC: public development wallet requires a local/private chain"
        if self._settle_rpc and self._settle_rpc != rpc:
            self._settle_w3 = None
        if self._settle_w3 is None:
            try:
                from web3 import Web3

                self._settle_w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 10, "allow_redirects": False}))
                self._settle_accounts = [str(a) for a in self._settle_w3.eth.accounts]
            except Exception as exc:
                self._settle_w3 = None
                return None, token, [], f"settlement chain is unreachable ({type(exc).__name__})"
        try:
            require_local_dev_chain(self._settle_w3, rpc)
        except Exception as exc:
            self._settle_w3 = None
            return None, token, [], f"unsafe settlement chain ({type(exc).__name__})"
        self._settle_rpc = rpc
        self._settle_signing_context = (self._settle_w3, rpc)
        return self._settle_w3, token, self._settle_accounts, ""

    def _payment_recipient(self, vu: Any, item: dict | None = None) -> str:
        """Where this hub wants to be paid, discovered the way a real client discovers it.

        The hub deliberately keeps the recipient OUT of its public manifest and publishes
        it in the x402 `accepts[].payTo` of a 402 instead. Reading the universe's own
        `payment_recipient` instead of asking got it wrong: the universe sets that to anvil
        accounts[0], while the bubble hub is configured to be paid at accounts[1] — and a
        deposit to the wrong address verifies as "moved no USDC to the configured
        recipient", which is exactly right and completely opaque.
        """
        if self._pay_to:
            return self._pay_to
        # The probe has to be a REAL invoke of something this hub sells, in the shape the
        # endpoint validates. Two versions of this got it wrong and both failed the same
        # silent way — falling back to the realm own accounts[0] while the hub is paid at
        # accounts[1]:
        #   `capability_id: "x402.discovery@v1"` — nothing sells it, so 404, and a 404
        #     carries no payment requirements;
        #   `capability_id` alone — `product_id` is REQUIRED, so 422, likewise no 402.
        # So it sends exactly what `_invoke` sends, minus the channel header.
        item = item or {}
        if not item.get("capability_id"):
            return str(getattr(vu, "payment_recipient", "") or "")
        try:
            with httpx.Client(timeout=8.0) as client:
                r = client.post(
                    f"{self.hub_url}/ai-market/v2/invoke",
                    json={
                        "product_id": item.get("product_id", ""),
                        "capability_id": item.get("capability_id", ""),
                        "source_hub": item.get("source_hub", "local"),
                        "input": {"task": "payment_discovery", "mode": "uni"},
                    },
                )
            header = r.headers.get("payment-required") or r.headers.get("PAYMENT-REQUIRED")
            try:
                body = r.json()
            except Exception:
                body = {}
            accepts = body.get("accepts") if isinstance(body, dict) else None
            if not accepts and header:
                import base64

                decoded = json.loads(base64.b64decode(header)) or {}
                accepts = decoded.get("accepts")
            for entry in accepts or []:
                pay_to = str((entry or {}).get("payTo") or "").strip()
                if pay_to.startswith("0x"):
                    self._pay_to = pay_to
                    print(f"[Buyer] hub takes deposits at {pay_to}")
                    return pay_to
            if not (accepts or header):
                print(
                    f"[Buyer] invoke returned HTTP {r.status_code} with no payment "
                    f"requirements: {r.text[:120]}"
                )
            not_sellable = isinstance(body, dict) and body.get("error") == "listing_not_sellable"
        except Exception as exc:
            print(f"[Buyer] could not read payment requirements: {exc}")
            not_sellable = False
        # A listing with no payout address of its own answers "not sellable" to the probe
        # (hub 3.14 seller-direct rails), which says nothing about where CHANNELS are paid.
        # The hub declares that wallet publicly, in its well-known `contracts` block.
        declared = self._declared_wallet()
        if declared:
            self._pay_to = declared
            print(f"[Buyer] hub declares its settlement wallet {declared}")
            return declared
        if not_sellable:
            # The hub answered, and its answer is "not this one". Guessing here sent the
            # deposit to the realm's accounts[0] while the bubble hub is paid at
            # accounts[1]: a transfer no open can ever accept. No deposit this round.
            print("[Buyer] that offer is not sellable and the hub declares no wallet; no deposit this round")
            return ""
        # Last resort: what this realm believes. Announced as a guess, not a fact.
        fallback = str(getattr(vu, "payment_recipient", "") or "")
        if fallback:
            print(f"[Buyer] falling back to the realm's own recipient {fallback[:10]}")
        return fallback

    def _declared_wallet(self) -> str:
        """The settlement wallet this hub publishes in `/.well-known/ai-market.json`, or ""."""
        try:
            with httpx.Client(timeout=8.0) as client:
                doc = client.get(f"{self.hub_url}/.well-known/ai-market.json").json()
            for entry in (doc.get("contracts") or {}).get("entries") or []:
                address = str((entry or {}).get("address") or "").strip()
                if entry.get("role") == "wallet" and address.startswith("0x") and len(address) == 42:
                    return address
        except Exception:
            pass
        return ""

    def _deposit_onchain(self, vu: Any, budget: float, item: dict | None = None) -> tuple[str, str]:
        """Actually pay the hub on this realm's chain. Returns (tx_hash, payer).

        The buyer used to send ``tx_hash="buyer-1757…"`` — a string, not a transaction —
        which a hub in production can only refuse. This realm has a chain, a token and a
        funded account, so the deposit is a real ERC-20 transfer and the hash is the real
        one: the same door, the same verifier and the same payer proof as a paying
        customer on Base. Returns ("", reason) when this realm has no chain to pay on.
        """
        w3, token_address, accounts, why = self._settlement_chain(vu)
        if why:
            return "", why
        recipient = self._payment_recipient(vu, item)
        if w3 is None or not w3.is_connected():
            return "", "this realm has no chain connection to pay on"
        if not token_address or not recipient:
            return "", "this realm has no settlement token or recipient yet"

        from eth_account import Account

        buyer = Account.from_key(UNI_BUYER_KEY).address
        unlocked = {str(a).lower() for a in accounts}
        if unlocked and buyer.lower() not in unlocked:
            # Signing the payer proof needs the key; sending the transfer needs the node to
            # have the account funded. Both or nothing — never a half-paid deposit.
            return "", f"buyer account {buyer[:10]} is not funded on this chain"

        token = w3.eth.contract(address=w3.to_checksum_address(token_address), abi=_ERC20_ABI)
        try:
            decimals = int(token.functions.decimals().call())
        except Exception:
            decimals = 18
        units = int(round(float(budget) * (10 ** decimals)))

        # Top up from the supply holder when the buyer cannot cover the round. Deliberately
        # generous: one transfer per many rounds beats one per round.
        balance = int(token.functions.balanceOf(buyer).call())
        if balance < units:
            # Whichever unlocked account actually HOLDS the tokens, not accounts[0] by
            # convention. On the bubble chain `deploy_uni_realm.py` splits the supply
            # between the hub's wallet and the buyer's and leaves accounts[0] with
            # nothing, so the assumed supplier would have reverted the moment the
            # buyer's own float ran out — years of rounds away, and silent when it came.
            top_up = units * 20
            supplier = ""
            for candidate in accounts:
                address = w3.to_checksum_address(candidate)
                if address.lower() == buyer.lower():
                    continue
                if int(token.functions.balanceOf(address).call()) >= top_up:
                    supplier = address
                    break
            if not supplier:
                return "", (
                    f"no unlocked account on this realm's chain holds "
                    f"{top_up / 10 ** decimals:.2f} tokens to top the buyer up with"
                )
            tx = token.functions.transfer(buyer, top_up).transact({"from": supplier})
            w3.eth.wait_for_transaction_receipt(tx, timeout=30)
            print(f"[Buyer] topped up {buyer[:10]} with {top_up / 10 ** decimals:.2f} tokens")

        tx = token.functions.transfer(
            w3.to_checksum_address(recipient), units
        ).transact({"from": w3.to_checksum_address(buyer)})
        receipt = w3.eth.wait_for_transaction_receipt(tx, timeout=30)
        if int(receipt.get("status", 0)) != 1:
            return "", "the deposit transaction reverted on this realm's chain"
        # The hub requires confirmations, and on an instant-mining chain the deposit's own
        # block is the head — so give it one more rather than weakening the hub's setting.
        try:
            w3.provider.make_request("evm_mine", [])
        except Exception:
            pass
        tx_hex = tx.hex() if hasattr(tx, "hex") else str(tx)
        if not tx_hex.startswith("0x"):
            tx_hex = "0x" + tx_hex
        return tx_hex, buyer

    def _sign_challenge(self, challenge: str) -> str:
        """Prove control of the paying wallet over the challenge the HUB handed back.

        The challenge is amount- and tx-bound and versioned by the hub; asking for it
        rather than rebuilding it means this client cannot drift out of agreement with
        whichever door it is talking to.
        """
        from eth_account import Account
        from eth_account.messages import encode_defunct
        from evm_dev_key_safety import require_local_dev_chain

        context = self._settle_signing_context
        if context is None:
            raise RuntimeError("Payer proof requires a verified local development settlement chain")
        w3, rpc = context
        current_rpc = (os.environ.get("ALIEN_UNIVERSE_BUYER_RPC") or rpc).strip().rstrip("/")
        require_local_dev_chain(w3, current_rpc)

        signed = Account.sign_message(
            encode_defunct(text=challenge), private_key=UNI_BUYER_KEY
        )
        signature = signed.signature.hex()
        return signature if signature.startswith("0x") else "0x" + signature

    def _open_channel(self, budget: float, vu: Any = None, item: dict | None = None) -> str | None:
        # A refused open does NOT un-send the money. The deposit is an on-chain transfer
        # made BEFORE the request, and the hub's own limiter — 20 opens per hour per
        # wallet, checked before it verifies anything — refuses plenty of requests whose
        # deposit was perfectly good. Paying again on the next round would strand another
        # one: on the first pass after the chain fix the buyer moved $96.60 to the hub
        # and got a 400 back, which is the hub behaving correctly and the client not.
        #
        # So an unspent deposit is kept and re-presented until some open accepts it. The
        # hub verifies the same transfer either way; nothing here is spent twice.
        if self._unspent:
            tx_hash = self._unspent["tx_hash"]
            payer = self._unspent["payer"]
            budget = float(self._unspent["usd"])
            print(f"[Buyer] re-presenting the unspent ${budget:.2f} deposit {tx_hash[:12]}")
        else:
            tx_hash, payer = self._deposit_onchain(vu, budget, item)
            if not tx_hash:
                self._last_open_error = f"no deposit made: {payer}"
                print(f"[Buyer] {self._last_open_error}")
                return None
            self._unspent = {"tx_hash": tx_hash, "payer": payer, "usd": float(budget)}
        self._opened_deposit_usd = float(budget)

        payload: dict[str, Any] = {
            "deposit_usd": budget,
            "tx_hash": tx_hash,
            "wallet": payer,
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                for attempt in (1, 2):
                    r = client.post(
                        f"{self.hub_url}/ai-market/v2/channel/open", json=payload
                    )
                    if r.status_code == 200:
                        data = r.json()
                        ch = data.get("channel") if isinstance(data.get("channel"), dict) else {}
                        # `open` mints a one-time debit secret and returns it ONCE. Without
                        # it the invoke path refuses with 402 even on a funded channel: a
                        # leaked channel id must not be enough to drain a deposit, so the
                        # id alone authorizes nothing. Dropping it is what left three
                        # "Invoke HTTP 402" lines under a channel that had really opened.
                        self._channel_secret = str(
                            data.get("channel_secret") or ch.get("channel_secret") or ""
                        )
                        if not self._channel_secret:
                            print("[Buyer] channel opened but no debit secret was returned")
                        self._unspent = {}          # this deposit is now a channel
                        self._channel_wallet = str(payer or "")
                        # What the hub credited and when it will expire the channel: the
                        # buyer reuses a channel on these, never on its own guesses.
                        credited = self._usd(ch.get("balance_usd", data.get("balance_usd")))
                        if credited is not None:
                            self._opened_deposit_usd = credited
                        self._channel_expires_at = _epoch(ch.get("expires_at") or data.get("expires_at"))
                        self._channel_dead = ""
                        return ch.get("channel_id") or data.get("channel_id")
                    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                    challenge = str((body or {}).get("challenge") or "").strip()
                    if attempt == 1 and challenge:
                        # Expected on the first try: the hub tells us what to sign.
                        payload["payer_signature"] = self._sign_challenge(challenge)
                        continue
                    self._last_open_error = f"HTTP {r.status_code}: {r.text[:160]}"
                    print(f"[Buyer] Channel open {self._last_open_error}")
                    if "configured recipient" in r.text:
                        # Final, unlike a rate limit or a not-yet-mined transfer: this
                        # deposit paid someone else, so no open will ever accept it.
                        # Re-presenting it would stall the realm for good.
                        print("[Buyer] dropping a deposit that paid the wrong recipient")
                        self._unspent = {}
                        self._pay_to = ""
                    return None
        except Exception as exc:
            # Type name only — _last_open_error reaches universe state / clients.
            self._last_open_error = type(exc).__name__
            print(f"[Buyer] Channel open error: {type(exc).__name__}")
            return None
        return None

    def _channel_for(
        self, needed: float, budget: float, vu: Any, item: dict
    ) -> str | None:
        """Reuse the open channel while it can still pay; open a new one only when it cannot.

        A payment channel exists so that ONE deposit funds MANY invokes. This buyer opened
        a fresh one every round — every 8 ticks, about 90 an hour — and the hub, correctly,
        capped it: "rate limit exceeded — max 20 channel opens per hour per wallet". So the
        realm economy would have stalled after twenty rounds however well the deposit door
        worked. One deposit now carries rounds until it is spent.
        """
        if (
            self._channel_id
            and needed > 0
            and self._channel_balance >= needed
            and not self._channel_dead
            and not self._channel_expiring()
        ):
            return self._channel_id
        if self._channel_id:
            # Spent, refused by the hub, or about to expire — settle it before asking for
            # another.
            self._close_channel(self._channel_id)
        channel_id = self._open_channel(budget, vu, item)
        if channel_id:
            self._channel_id = channel_id
            # What the hub credited, which is the deposit it verified — not the budget
            # this round happened to draw. A re-presented deposit carries its own amount.
            self._channel_balance = self._opened_deposit_usd or budget
        return channel_id

    def _input_for(self, item: dict) -> dict:
        """An input this capability will accept, built from the schema it publishes."""
        schema = item.get("input_schema") or self._schema_for(item.get("capability_id") or "")
        built = sample_input(schema) if schema else {}
        if isinstance(built, dict) and built:
            return built
        # No schema to read: the old fixed payload is the only guess left, and a provider
        # that refuses it is refusing honestly.
        return {"task": "external_ai_purchase", "mode": "uni"}

    def _schema_for(self, capability_id: str) -> Any:
        """The schema from the cached catalogue, for offers that came from `_search`."""
        for row in self._catalogue_rows:
            if row.get("capability_id") == capability_id:
                return row.get("input_schema")
        return None

    def _channel_headers(self, channel_id: str) -> dict[str, str]:
        """Both halves of a channel authorization: the id, and the secret that debits it."""
        headers = {"X-Payment-Channel": channel_id}
        if self._channel_secret:
            headers["X-Payment-Channel-Secret"] = self._channel_secret
        return headers

    def _invoke(self, item: dict, channel_id: str) -> dict | None:
        try:
            with httpx.Client(timeout=_INVOKE_TIMEOUT_S) as client:
                r = client.post(
                    f"{self.hub_url}/ai-market/v2/invoke",
                    json={
                        "product_id": item.get("product_id", ""),
                        "capability_id": item.get("capability_id", ""),
                        "source_hub": item.get("source_hub", "local"),
                        "input": self._input_for(item),
                    },
                    headers=self._channel_headers(channel_id),
                )
                if r.status_code == 200:
                    return r.json()
                # The status alone ("Invoke HTTP 403") named no cause; the hub says which.
                print(f"[Buyer] Invoke HTTP {r.status_code} for {item.get('capability_id', '?')}: {r.text[:160]}")
                detail = ""
                with contextlib.suppress(ValueError):
                    body = r.json()
                    if isinstance(body, dict):
                        detail = str(body.get("detail") or body.get("error") or "")
                self._last_refusal = f"HTTP {r.status_code} {detail or r.text[:80]}".strip()
                if r.status_code == 402 and any(d in detail.lower() for d in _DEAD_CHANNEL_DETAILS):
                    self._channel_dead = detail
                return None
        except Exception as exc:
            print(f"[Buyer] Invoke error for {item.get('capability_id', '?')}: {exc}")
            return None

    def _close_channel(self, channel_id: str) -> None:
        try:
            with httpx.Client(timeout=5.0) as client:
                body: dict[str, Any] = {"channel_id": channel_id}
                if self._channel_wallet:
                    # A channel opened with a wallet is closed by that wallet — the secret
                    # alone answered "wallet does not match channel owner" at every
                    # turnover, which left each spent channel open on the hub.
                    body["wallet"] = self._channel_wallet
                r = client.post(
                    f"{self.hub_url}/ai-market/v2/channel/close",
                    json=body,
                    # Closing settles money, so it wants the debit secret too — the same
                    # one `open` handed out once. Without it: "Channel close HTTP 400".
                    headers=self._channel_headers(channel_id),
                )
                if r.status_code != 200:
                    print(f"[Buyer] Channel close HTTP {r.status_code}: {r.text[:120]}")
        except Exception as exc:
            print(f"[Buyer] Channel close error: {exc}")
        finally:
            # One secret per channel, and this channel is done.
            self._channel_secret = ""
            self._channel_wallet = ""
            if channel_id == self._channel_id:
                self._channel_id = ""
                self._channel_balance = 0.0
                self._channel_expires_at = 0.0
                self._channel_dead = ""
