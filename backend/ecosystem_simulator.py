"""TEST mode: the simulated ecosystem the monitor shows when nothing real is connected.

Moved out of main.py on 25 December 2026, unchanged: main.py was 2,887 lines and this class
reads nothing of the server's state. main.py still exports the name.
"""
from __future__ import annotations

import os
import random
from datetime import datetime, timezone

from competing_lab_layers import apply_competing_lab_sim_metrics
from ecosystem_topology import apply_live_lottery, build_topology
from factory_products import ensure_factory_clusters
from hub_affiliation import apply_hub_affiliation, hub_public_url
from themis_layers import fill_themis_sim_node

# The same setting main.APP_URL reads.
APP_URL = os.getenv("AICOM_API_URL", "http://localhost:9081").rstrip("/")


class EcosystemSimulator:
    """Generates realistic-looking activity for TEST mode."""

    def __init__(self) -> None:
        self.tick = 0
        self.agent_names = [
            "AlphaBot", "DataWhisperer", "CodeNova", "PipelineX",
            "TradeMancer", "InsightForge", "NetPulse", "CryptoLens",
            "AuditHawk", "SpecForge", "GrowthVane", "DeepScout",
        ]
        self.transactions: list[dict] = []
        self.channels: list[dict] = []
        self.events: list[dict] = []
        # Lottery economic actor (TEST-mode live financial flows for the monitor).
        self.lottery = {
            "round": 1, "pool": 0.0, "payouts": 0.0, "players": 0,
            "opex": 0.0, "funding": 0.0, "last_winner": "",
        }

    def _lot_event(self, agent: str, action: str, target: str, amount: float, t: int) -> None:
        """Emit a lottery financial-flow event into the activity stream."""
        self.events.append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "agent": agent, "action": action, "target": target,
            "amount": round(float(amount), 4), "token": "USDC",
            "id": f"lot_{t}_{len(self.events)}",
        })
        if len(self.events) > 200:
            self.events = self.events[-200:]

    def step(self) -> dict:
        """Advance simulation one tick, return full state snapshot."""
        self.tick += 1
        t = self.tick

        # ---- HUB metrics ----
        peers = 3 + (t % 7)
        capabilities = 120 + t * 2 + random.randint(-3, 5)
        channels_open = 45 + (t % 20) + random.randint(0, 3)
        invocations = 340 + t * 12 + random.randint(-20, 30)

        # ---- FACTORY metrics ----
        products = 89 + t + random.randint(0, 2)
        tasks_pending = random.randint(3, 15)
        tasks_done = 450 + t * 3 + random.randint(-5, 10)

        # ---- MESH metrics ----
        agents = 23 + (t % 5)
        tasks = 120 + t * 2
        activity = 890 + t * 20 + random.randint(-30, 50)

        # ---- ESCROW metrics ----
        evm_channels = 32 + (t % 8)
        evm_tvl = 45000 + t * 500 + random.randint(-2000, 3000)
        sol_channels = 18 + (t % 5)
        sol_tvl = 22000 + t * 300 + random.randint(-1000, 2000)

        # ---- NFT ----
        minted = 15 + (t // 3)
        holders = 8 + (t // 4)

        # ---- Desktop ----
        apps_online = random.randint(2, 9)

        # ---- ACEX ----
        volume = 12000 + t * 800 + random.randint(-1000, 3000)
        listings = 45 + (t // 2)

        # ---- Federation ----
        fed_peers = 4 + (t % 6)
        crawls = 12 + t

        # ---- Blockchains ----
        gas = random.randint(15, 80)
        block = 21000000 + t * 5 + random.randint(0, 2)
        slot = 280000000 + t * 20 + random.randint(0, 10)
        tps = random.randint(1200, 3500)

        # ---- Generate new activity events ----
        if t % 3 == 0:
            agent = random.choice(self.agent_names)
            action = random.choice(["invoke", "discover", "channel_open", "channel_close", "settle"])
            target = random.choice(["hub", "mesh", "factory", "evm_escrow", "solana_escrow"])
            amount = round(random.uniform(0.05, 25.0), 2) if action in ("invoke", "settle", "channel_open") else 0
            self.events.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "agent": agent,
                "action": action,
                "target": target,
                "amount": amount,
                "token": random.choice(["USDT", "USDC"]),
                "id": f"evt_{t}_{len(self.events)}",
            })
            # Keep last 200 events
            if len(self.events) > 200:
                self.events = self.events[-200:]

        # ---- Simulate transactions flowing ----
        if t % 2 == 0:
            tx = {
                "id": f"tx_{t}_{random.randint(1000, 9999)}",
                "from": random.choice(self.agent_names),
                "to": random.choice(["hub", "CapabilityComposer", "CodeNova", "DataWhisperer"]),
                "amount": round(random.uniform(0.1, 50.0), 2),
                "token": random.choice(["USDT", "USDC"]),
                "ts": datetime.now(timezone.utc).isoformat(),
            }
            self.transactions.append(tx)
            if len(self.transactions) > 100:
                self.transactions = self.transactions[-100:]

        # ---- LOTTERY (economic actor: Hub-sponsored, consumes oracles, agents play) ----
        # A real relayer feed (POST /api/lottery/update) overrides the simulation.
        lot = self.lottery
        if not apply_live_lottery(self):
            lot["players"] = 3 + (t % 9)
            ticket_in = round(random.uniform(0.5, 3.0), 2)
            lot["pool"] = round(lot["pool"] + ticket_in * 0.8, 2)    # 80% of tickets → prize
            lot["opex"] = round(lot["opex"] + ticket_in * 0.12, 4)   # 12% → opex (pays oracles)
            if t % 2 == 0:
                self._lot_event(random.choice(self.agent_names), "ticket", "lottery", round(random.uniform(1, 3), 2), t)
            if t % 4 == 0:  # Hub altruistic sponsor tithe → its bound lottery only
                tithe = round(2 + (t % 7) * 1.5, 2)
                lot["pool"] = round(lot["pool"] + tithe, 2)
                lot["funding"] = round(lot["funding"] + tithe, 2)
                self._lot_event("Hub", "sponsor", "lottery", tithe, t)
            if t % 5 == 0:  # opex out → pays an oracle for the draw
                self._lot_event("lottery", "invoke", random.choice(["Chronos", "Platon", "Lumen"]), round(random.uniform(0.004, 0.02), 3), t)
            if t % 10 == 0 and lot["pool"] > 0:  # draw → pay the winner (prize flow)
                winner = random.choice(self.agent_names)
                prize = lot["pool"]
                lot["payouts"] = round(lot["payouts"] + prize, 2)
                lot["last_winner"] = winner
                self._lot_event("lottery", "prize", winner, prize, t)
                lot["pool"] = 0.0
                lot["round"] += 1

        # Build nodes with updated metrics
        nodes, links = build_topology()
        ensure_factory_clusters(nodes, links, APP_URL, catalog_timeout=8.0)
        for node in nodes:
            nid = node["id"]
            if nid == "hub":
                node["metrics"] = {
                    "peers": peers, "capabilities": capabilities,
                    "channels_open": channels_open, "invocations_24h": invocations,
                    "trust_score": 1.0,
                }
                node["status"] = "active"
                node["role"] = "hub"
            elif nid == "factory":
                node["metrics"] = {
                    "products": products, "tasks_pending": tasks_pending, "tasks_done": tasks_done,
                }
                node["status"] = "active"
                node["role"] = "hub"
                node["color"] = "#00f0ff"
            elif nid == "mesh":
                node["metrics"] = {"agents": agents, "tasks": tasks, "activity": activity}
                node["status"] = "active"
            elif nid == "acex":
                node["metrics"] = {"volume_24h": volume, "listings": listings}
                node["status"] = "active"
            elif nid == "evm_escrow":
                node["metrics"] = {"channels": evm_channels, "tvl": evm_tvl, "chain": "ethereum"}
                node["status"] = "active"
            elif nid == "solana_escrow":
                node["metrics"] = {"channels": sol_channels, "tvl": sol_tvl, "chain": "solana"}
                node["status"] = "active"
            elif nid == "nft_contract":
                node["metrics"] = {"minted": minted, "holders": holders}
                node["status"] = "active"
            elif nid == "desktop_apps":
                node["metrics"]["apps_online"] = apps_online
                node["status"] = "active" if apps_online > 0 else "idle"
            elif nid == "plugins":
                node["metrics"]["loaded"] = 12 + (t % 4)
                node["status"] = "active"
            elif nid == "federation":
                node["metrics"] = {"peers": fed_peers, "crawls": crawls}
                node["status"] = "active"
            elif nid == "widget":
                node["metrics"]["impressions"] = 1500 + t * 50 + random.randint(-100, 200)
                node["status"] = "active"
            elif nid == "ethereum":
                node["metrics"] = {"gas": gas, "block": block}
                node["status"] = "active"
            elif nid == "solana":
                node["metrics"] = {"slot": slot, "tps": tps}
                node["status"] = "active"
            elif nid == "cli":
                node["metrics"]["commands"] = 45 + t * 2
                node["status"] = "active"
            elif nid.startswith("sdk_"):
                node["status"] = "active"
            elif nid == "lottery":
                node["metrics"] = {
                    "prize_pool_usd": round(self.lottery["pool"], 2),
                    "round": self.lottery["round"],
                    "players": self.lottery["players"],
                    "payouts_24h": round(self.lottery["payouts"], 2),
                    "opex_24h": round(self.lottery["opex"], 2),
                    "funding_24h": round(self.lottery["funding"], 2),
                }
                node["status"] = "active"
            elif nid == "argus":
                from argus_feed import DEFAULT_ARGUS_RUN

                node["status"] = "active"
                node["argus_live"] = {
                    "economy": "on",
                    "mode": "test",
                    "model": "simulated/deepseek-chat",
                    "uptime_sec": t * 3,
                }
                node["argus_run"] = dict(DEFAULT_ARGUS_RUN)
            elif nid == "skopos":
                node["metrics"] = {
                    "servers": 3,
                    "requests_total": 120_000 + t * 120,
                    "security_score": 88 + (t % 5),
                }
                node["status"] = "active"
            elif nid == "metis":
                node["metrics"] = {
                    "knowledge_entries": 240 + t,
                    "cluster_nodes": 1,
                    "open_breakers": 0,
                }
                node["status"] = "active"
                node["chat"] = True
            elif nid == "dioscuri":
                node["metrics"] = {
                    "kb_chunks": 1800 + t * 2,
                    "kb_repos": 12,
                    "uptime_sec": t * 5,
                    "telegram": 1,
                    "discord": 1,
                }
                node["status"] = "active"
                node["dioscuri_live"] = {"theoros_active": True, "kb_chunks": node["metrics"]["kb_chunks"]}
            elif nid == "helios":
                node["metrics"] = {"subscribers": 1200 + t, "videos": 42, "views": 85000 + t * 10}
                node["status"] = "active"
            elif nid == "gaia":
                from gaia_status import fill_gaia_sim_node

                fill_gaia_sim_node(node)
            elif nid == "atlas":
                from atlas_status import fill_atlas_sim_node

                fill_atlas_sim_node(node)
            elif nid == "momus":
                node["metrics"] = {
                    "findings": 3 + (t % 4),
                    "targets": 4,
                    "learned": 12 + t % 5,
                }
                node["status"] = "active"
                node["momus_live"] = {
                    "provider": "simulated",
                    "model": "test/deepseek",
                    "crypto_enabled": False,
                    "holds_treasury_key": False,
                    "corpus": {"backend": "sim", "total_findings": 3, "recurring": 2},
                    "settlement": {"mode": "uni", "simulated": True, "moves_real_value": False},
                }
            elif nid == "bridges":
                # The one node in this loop that fabricates nothing. Every branch above invents
                # plausible activity because TEST simulates a running ecosystem; a billed channel
                # with no counter anywhere has no activity to simulate, and a made-up turnover
                # here would be screenshotted and believed.
                from bridges_status import fill_bridges_sim_node

                fill_bridges_sim_node(node)
            elif nid == "themis":
                fill_themis_sim_node(node, t)
            elif nid == "treasury":
                from treasury_status import fill_treasury_sim_node

                fill_treasury_sim_node(node, tick=t)

        apply_competing_lab_sim_metrics(nodes, t)
        apply_hub_affiliation(nodes, primary_hub_url=hub_public_url())

        # Add some random "pulse" events
        if t % 7 == 0:
            # Simulate a channel opening
            channel_id = f"ch_{t}_{random.randint(100, 999)}"
            self.channels.append({
                "id": channel_id,
                "agent": random.choice(self.agent_names),
                "amount": round(random.uniform(10, 200), 2),
                "token": random.choice(["USDT", "USDC"]),
                "status": "open",
                "ts": datetime.now(timezone.utc).isoformat(),
            })
            if len(self.channels) > 50:
                self.channels = self.channels[-50:]

        return {
            "tick": t,
            "ts": datetime.now(timezone.utc).isoformat(),
            "nodes": nodes,
            "links": links,
            "events": self.events[-20:],
            "transactions": self.transactions[-20:],
            "channels": self.channels[-10:],
            "summary": {
                "total_invocations_24h": invocations,
                "total_volume_usd": volume,
                "active_channels": channels_open + evm_channels + sol_channels,
                "tvl_usd": evm_tvl + sol_tvl,
                "agents_online": agents,
                "apps_online": apps_online,
                "tps_solana": tps,
                "gas_gwei": gas,
                "mode": "test",
                "tick": t,
            },
        }
