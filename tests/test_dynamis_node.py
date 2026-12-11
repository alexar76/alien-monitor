"""DYNAMIS on the map: registered in TEST/LIVE and UNI, and honest about who is connected.

The node draws only what the DYNAMIS server publishes for free (/healthz, /v1/providers, /v1/terms);
the monitor never calls a model or opens a GPU session. An empty provider list is idle, not offline.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import dynamis_status  # noqa: E402
from dynamis_layers import dynamis_node_spec, dynamis_topology_links  # noqa: E402
from ecosystem_layout import NODE_POSITIONS  # noqa: E402

MAC = {
    "id": "p63a34763158190ce5311", "name": "Alex Mac M4 (pilot)", "status": "serving", "site": "alex-home",
    "os": "darwin/arm64", "gpu": {"name": "Apple M4", "vramTotalGb": 24, "bandwidthGbs": 120, "unified": True},
    "models": [{"engine": "lmstudio", "id": "qwen3.8-27b-mlx", "kind": "chat", "loaded": True},
               {"engine": "lmstudio", "id": "nomic-embed", "kind": "embed"}],
    "tariffs": [{"capability": "chat", "price": 0.09}],
    "buyerTariffs": [{"capability": "chat", "price": 0.1, "providerPrice": 0.09}],
    "reserved": False, "pilot": True, "url": "https://dynamis.modelmarket.dev/p/p63a34763158190ce5311/",
    "wallet": "0xsecret-not-carried",
}


@pytest.fixture(autouse=True)
def _no_cache():
    if hasattr(dynamis_status.fetch_dynamis_status_sync, "cache_clear"):
        dynamis_status.fetch_dynamis_status_sync.cache_clear()
    yield


def _node():
    return dynamis_node_spec()


def test_the_node_is_in_build_topology_with_its_edge():
    import main

    nodes, links = main.build_topology()
    assert "dynamis" in {n["id"] for n in nodes}
    assert ("dynamis", "hub") in {(link["source"], link["target"]) for link in links}


def test_uni_seeds_the_node_because_it_ignores_build_topology():
    import universe_seeding

    assert hasattr(universe_seeding.EntitySeedingMixin, "_seed_dynamis_entity")


def test_its_place_is_clear_of_every_other_node():
    me = NODE_POSITIONS["dynamis"]
    for other, pos in NODE_POSITIONS.items():
        if other != "dynamis":
            assert math.dist((me["x"], me["y"], me["z"]), (pos["x"], pos["y"], pos["z"])) >= 4.5, other


def test_a_connected_provider_is_drawn_with_its_card_and_without_its_wallet():
    nodes = [_node()]
    status = {"health": {"ok": True, "version": "0.1.0", "feeBps": 1000},
              "providers": [dynamis_status._provider_facts(MAC)],
              "terms": {"feeBps": 1000, "payments": "off"}}
    dynamis_status.apply_dynamis_to_nodes(nodes, status)
    node = nodes[0]
    assert node["status"] == "active"
    assert node["metrics"] == {"providers": 1, "gpu_gb": 24.0, "models": 2}
    live = node["dynamis_live"]
    assert live["fee_bps"] == 1000 and live["payments"] == "off"
    p = live["providers"][0]
    assert p["gpu"] == "Apple M4" and p["engine"] == "lmstudio" and p["price_per_m"] == 0.1  # the buyer's price
    assert "wallet" not in p and "0xsecret" not in repr(live)


def test_no_provider_is_idle_and_an_unreachable_server_is_offline():
    nodes = [_node()]
    dynamis_status.apply_dynamis_to_nodes(nodes, {"health": {"ok": True}, "providers": [], "terms": {}})
    assert nodes[0]["status"] == "idle"
    dynamis_status.apply_dynamis_to_nodes(nodes, None)
    assert nodes[0]["status"] == "offline" and "dynamis_live" not in nodes[0]


def test_rows_that_are_not_providers_are_dropped():
    assert dynamis_status._provider_facts("x") is None
    assert dynamis_status._provider_facts({"name": "no id"}) is None


def test_the_hub_peer_folds_onto_this_node():
    from canonical_peers import canonical_node_id_for_peer

    assert canonical_node_id_for_peer({"url": "https://dynamis.modelmarket.dev", "label": "DYNAMIS GPU federation"}) == "dynamis"


def test_topology_links_name_the_hub():
    assert dynamis_topology_links() == [{"source": "dynamis", "target": "hub", "label": "Signed node, capabilities listed"}]
