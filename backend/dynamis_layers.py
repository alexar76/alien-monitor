"""DYNAMIS node — GPUs and models shared by their owners, on the Alien Monitor map.

Owners connect their own computers through an outbound tunnel; buyers reach a model on someone's card,
or rent the card for minutes. DYNAMIS is a signed node of the federation: the Hub lists its capabilities
(dynamis.chat, dynamis.embed, dynamis.gpu.session) and routes buyers to it.
"""

from __future__ import annotations

from typing import Any

from dynamis_status import dynamis_links, dynamis_public_url
from ecosystem_layout import node_position

DYNAMIS_COLOR = "#7c5cff"


def dynamis_node_spec(*, mode: str = "real") -> dict[str, Any]:
    _ = mode
    return {
        "id": "dynamis",
        "label": "DYNAMIS",
        "group": "infra",
        "icon": "gpu",
        "description": (
            "GPUs and models shared by their owners. Each provider runs a small agent that keeps one "
            "outbound tunnel and opens only the model engine's chat and embeddings, rebuilt from an "
            "allowlist; buyers use a model on someone's card or rent the card for minutes. A signed "
            "node of the federation: the Hub lists its capabilities. An empty list means no provider "
            "computer is connected right now. The provider sees the requests sent to it."
        ),
        "metrics": {"providers": 0},
        "status": "offline",
        "position": node_position("dynamis"),
        "color": DYNAMIS_COLOR,
        "url": dynamis_public_url(),
        "links": dynamis_links(),
    }


def dynamis_topology_links() -> list[dict[str, str]]:
    return [{"source": "dynamis", "target": "hub", "label": "Signed node, capabilities listed"}]
