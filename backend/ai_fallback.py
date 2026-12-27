"""The monitor assistant's answers when no model is configured or the model fails.

Moved out of main.py on 25 December 2026, unchanged: 560 of its 2,887 lines were this one
chain of hand-written branches. main.py still exports `_fallback_answer`, `_LIVE_OR` and
`_GIVE_UP`.
"""
from __future__ import annotations

import os

from ai_nav_actions import match_live_node_id
from ecosystem_registry import live_component_answer

# The server's mode from the environment, fixed at start: the same rule as main.MODE.
MODE = os.getenv("ALIEN_MODE", "test").strip().lower()
MODE = MODE if MODE in ("test", "real", "universe") else "test"


# The give-up line, in three languages, with one guard in front of all of them.
#
# `_fallback_answer` is a chain of hand-written `if "<name>" in q` branches, so a component is
# answerable only if somebody wrote a branch for it. That is precisely how this assistant denied
# LOGOS, and later CHARON: both existed and were callable, neither had a branch. Consulting the
# live federation first means the answer set maintains itself; the wording below is only reached
# when the federation has never heard of it either.
_GIVE_UP = {
    "ru": "Спросите о хабе, SKOPOS, Metis, THEMIS, DIOSCURI, MOMUS, контрактах, плагинах, mesh или ACEX.",
    "es": "Pregunta sobre hub, SKOPOS, Metis, THEMIS, DIOSCURI, MOMUS, contratos, plugins o mesh.",
    "en": ("Ask about the hub, SKOPOS, Metis, THEMIS, DIOSCURI, MOMUS, contracts, plugins, "
           "desktop apps, service mesh, ACEX, SDKs, or current ecosystem state."),
}


def _LIVE_OR(locale: str, q: str, live_hint: str, state: dict | None = None) -> str:
    """The registry, then the map, then the give-up line — in that order.

    `_GIVE_UP` names one deployment's products, so on any other map it recommends a
    stranger's components while the viewer's own hub sits on screen. The graph is the only
    source that is right on every deployment, so it goes in front.
    """
    try:
        live = live_component_answer(q)
    except Exception:
        live = ""
    if not live and state:
        from live_graph import graph_overview

        try:
            live = graph_overview(state, locale)
        except Exception:
            live = ""
    return (live or _GIVE_UP.get(locale, _GIVE_UP["en"])) + live_hint


def _fallback_answer(
    question: str,
    locale: str = "en",
    state: dict | None = None,
    mode: str | None = None,
) -> str:
    q = question.lower()
    live_hint = ""
    if state:
        summary = state.get("summary") or {}
        tick = state.get("tick", summary.get("tick", "?"))
        m = (mode or summary.get("mode") or "unknown").upper()
        live_hint = f" [Сейчас: режим {m}, tick {tick}.]" if locale == "ru" else (
            f" [Now: mode {m}, tick {tick}.]" if locale == "en" else f" [Ahora: modo {m}, tick {tick}.]"
        )

    # No LLM key must not turn discovery off. The graph is already the authoritative
    # live registry, so answer an exact live id/label before the hand-written FAQ. This
    # makes a newly announced KOVA, AEGIS, Atlas or Momus visible to the assistant on the
    # same tick it becomes visible on the map. Identity remains namespaced by parent Hub;
    # two providers called "Atlas" therefore remain two distinct components.
    live_match: dict | None = None
    live_id = match_live_node_id(question, state)
    if state and live_id:
        live_match = next(
            (
                node for node in state.get("nodes") or []
                if isinstance(node, dict) and str(node.get("id") or "") == live_id
            ),
            None,
        )
    if live_match is not None:
        # The graph is a graph: what a node is wired to is most of the answer to "where is
        # it". This used to report only label, status and url — enough to prove the node
        # existed, not enough to place it — so `live_graph.describe_node` walks the links.
        from live_graph import describe_node

        described = describe_node(state, str(live_match.get("id") or ""), locale)
        if described:
            return described + live_hint
    if locale == "ru":
        if "lumen" in q or "репутац" in q or "довер" in q or "trust" in q:
            return (
                "LUMEN — оракул репутации: EigenTrust/PageRank по графу доверия (i доверяет j), "
                "демпфирование d=0.85 — узлы, которым доверяют доверенные, ранжируются выше. "
                "Скалярный trust: плагин reputation + trust_score пиров федерации "
                "(/ai-market/v2/federation/peers). Кнопка РЕП в мониторе открывает этот граф "
                "по текущему режиму (TEST — симуляция, LIVE/UNI — реальный trust)."
                + live_hint
            )
        if "оракул" in q or "oracle" in q:
            return (
                "7 оракулов math-as-a-service (AIMarket v2, единый oracle-family порт 9400): "
                "Platon (32D-хаос: рандом/beacon/steering, 9200), Chronos (Wesolowski VDF, 9300), "
                "Lattice (последовательности Холтона, 9301), Murmuration (робастный консенсус, 9302), "
                "Lumen (репутация EigenTrust/PageRank, 9303), Colony (TSP с гарантией зазора, 9304), "
                "Turing (blue-noise сэмплинг, 9305). Портал: oracles.modelmarket.dev."
                + live_hint
            )
        if "hub" in q or "хаб" in q:
            return "AIMarket Hub — федеративный каталог AI-возможностей с маршрутизацией микроплатежей. Порт 9083. discover → channel → invoke → settle. 15 плагинов."
        if "channel" in q or "payment" in q or "канал" in q or "платеж" in q or "платёж" in q or "микроплат" in q:
            return (
                "Платёжные каналы — off-chain линии USDT/USDC: open (предоплата) → invoke → close (расчёт + возврат остатка). "
                "EVM: AIMarketEscrow + EIP-712; Solana: aimarket-escrow (Anchor, USDC). "
                "Эндпоинты Hub: POST /ai-market/v2/channel/open и /channel/close."
                + live_hint
            )
        if "contract" in q or "контракт" in q or "escrow" in q:
            return "Два эскроу: AIMarketEscrow (EVM) и aimarket-escrow (Solana). Каналы USDT/USDC. NFT ERC-721 для entitlements."
        if "plugin" in q or "плагин" in q:
            return "15 плагинов через entry_points 'aimarket.plugins': safety, TEE, channels, streaming, reputation, auction, orchestrator, NFT, ZK, provenance, MCP, personas, promo, dataset, data-cap."
        if "desktop" in q or "app" in q or "flutter" in q:
            return "9 десктопных приложений: 8 Flutter + 1 Rust/Tauri (Local Security Audit). Dart SDK к хабу."
        if "mesh" in q or "меш" in q:
            return "AI Service Mesh (8090): discovery, zero-trust, escrow, оркестрация агентов."
        if "acex" in q:
            return "ACEX — рынок капитала AI-агентов: ALP, CapShares, AgentNotes, Pulse AMM."
        if "skopos" in q or "скопос" in q:
            return (
                "SKOPOS (Σκοπός) — спутник наблюдаемости флота AICOM: аналитика nginx/Apache по SSH, "
                "Security Center с 3D-картой угроз, история сканов и AI-аналитик. "
                "Дашборд: skopos.modelmarket.dev · репо: alexar76/skopos. "
                "На карте — узел observability на западной полке рядом с Metis."
                + live_hint
            )
        if "warden" in q or "варден" in q or "варден" in q or "файрвол" in q or "firewall" in q:
            return (
                "WARDEN — сам MCP-файрвол, отдельный npm-пакет `@aimarket/warden` "
                "(репо: alexar76/warden), без рантайм-зависимостей. На карте он ЕСТЬ — бирюзовый "
                "узел группы security между MOMUS и ARGUS, — но нарисован как СЛОЙ, а не хост: это "
                "библиотека, работающая внутри процесса того MCP-хоста, который её подключил, у неё "
                "нет ни порта, ни демона, ни своего /health. Поэтому телеметрия берётся с двух "
                "концов, у которых адрес есть: MOMUS публикует подписанный threat feed (в метриках "
                "узла — число записей, отказы публикации, свежесть фида против окна 24 ч и "
                "закреплённый ключ Ed25519), а ARGUS — референсный хост, поэтому блокировки видны в "
                "его телеметрии. `builtin_floor: 11` — то, что WARDEN применяет вообще без фида. "
                "Цепочка гейтов: статический скан всех полей определения инструмента (ruleset v26) → "
                "подписанный threat feed → origin (объявлен оператором или предложен удалённым "
                "каталогом) → pin определений и launch-identity. Решает только по локальным фактам: "
                "без оракула, без сети во время проверки, и оценка 0..1 — своя композитная, а НЕ "
                "репутация LUMEN (тот гейт удалён). Ставится перед любым MCP-хостом без перехода на "
                "ARGUS. THEMIS — шлюз до публикации, WARDEN — на вызове."
                + live_hint
            )
        if "momus" in q or "момус" in q or "момос" in q or "red team" in q or "красн" in q:
            return (
                "MOMUS (Μῶμος) — автономный red team экосистемы: безопасные read-only пробы "
                "против собственных компонентов, findings с подписью Ed25519, самообучение. "
                "Находит и подписывает, но не может платить себе — платит Treasury (отдельный ключ). "
                "Live: momus.modelmarket.dev · репо: alexar76/momus. На карте — узел security рядом с ARGUS."
                + live_hint
            )
        if (
            "themis" in q
            or "темис" in q
            or "темид" in q
            or "допуск" in q
            or "supply chain" in q
            or ("цепочк" in q and "постав" in q)
        ):
            return (
                "THEMIS (Θέμις) — шлюз допуска публикации AIMarket для сторонних агентов, "
                "MCP и плагинов. Подписанное решение approve / review / reject по манифесту, "
                "полномочиям, evidence и политике. Это НЕ Metis (познание) и НЕ WARDEN "
                "(файрвол на invoke). Режим Hub по умолчанию off, пока оператор не включит "
                "advisory/enforce. Capability: agent.security.supply-chain.audit@v1. "
                "Репо: alexar76/themis. На карте — узел THEMIS у Hub/Factory; скажите "
                "«покажи THEMIS» / «где темис?»."
                + live_hint
            )
        if (
            "hestia" in q
            or "гести" in q
            or "очаг" in q
            or "hearth" in q
            or "хостед" in q
        ):
            return (
                "HESTIA (Ἑστία) — очаг: изолированный hosted-runtime провайдеров "
                "способностей AIMarket на машинах оператора. Это НЕ каталог Hub, НЕ Factory "
                "и НЕ доска работ. Агенты появляются только после явного подписанного "
                "деплоя на этот хост; пустой roster значит «здесь никто не хостится», "
                "а не «рынок пуст». Isolation first. THEMIS по-прежнему может отказать "
                "в старте. Hub остаётся рынком. Live: hestia.modelmarket.dev · лендинг: "
                "alexar76.github.io/hestia/ · репо: alexar76/hestia. На карте — янтарный "
                "шар над Hub/THEMIS/Factory; скажите «покажи HESTIA» / «где очаг?»."
                + live_hint
            )
        if "treasury" in q or "трезури" in q or "трежери" in q or "казна" in q or "казн" in q:
            return (
                "Treasury — отдельный плательщик bounty за находки MOMUS: свой ключ и контейнер, "
                "выплата только после независимой верификации. MOMUS находит; Treasury платит. "
                "Live: momus.modelmarket.dev/treasury · репо: alexar76/treasury."
                + live_hint
            )
        if "bridges" in q or "бридж" in q or "мост" in q or "langchain" in q or "crewai" in q or "autogen" in q:
            return (
                "Bridges (aimarket-bridges) — третий платный канал вызовов после хаба и меша: "
                "возможности AIMarket как нативные инструменты в LangChain/LangGraph, CrewAI и "
                "AutoGen. Подписанные чеки проверяются ключом ИСТОЧНИКА возможности (не хаба), "
                "жёсткий потолок budget_usd резервируется ДО вызова. Это клиентская библиотека "
                "(pip aimarket-bridges), а не сервис: она работает внутри процесса покупателя. "
                "Поэтому на карте у узла НЕТ цифр оборота — их никто не считает; пустые метрики "
                "означают «не измеряется», а не «ноль». Доки: modeldev.modelmarket.dev/bridges/."
                + live_hint
            )
        if "metis" in q or "метис" in q:
            return (
                "METIS (μῆτις) — распределённый когнитивный слой над любым LLM: "
                "Understanding Council → confidence gate (fail-closed) → MoA → verifier. "
                "OpenAI-compatible API; опциональный confidence gate для AI-Factory. "
                "В мониторе — узел cognition + чат-панель, когда Metis online."
                + live_hint
            )
        if "dioscuri" in q or "диоскур" in q or "castor" in q or "pollux" in q:
            return (
                "DIOSCURI — близнецы CASTOR (Telegram) и POLLUX (Discord) с общей базой MNEMOSYNE "
                "(GitHub-sync, AEGIS firewall). THEOROS пишет колонку #the-canon. "
                "Репо: alexar76/dioscuri."
                + live_hint
            )
        if "theoros" in q or "теорос" in q or "canon" in q:
            return (
                "THEOROS — Agent Sovereignty Canon (семь принципов суверенности агентов). "
                "Лендинг: alexar76.github.io/theoros · runtime через DIOSCURI #the-canon."
                + live_hint
            )
        if "helios" in q or "гелиос" in q:
            return (
                "HELIOS — медиа/YouTube-агент экосистемы (рост канала, контент). "
                "Репо: alexar76/helios · узел на 3D-карте рядом с DIOSCURI."
                + live_hint
            )
        if ("gaia" in q or "гайя" in q or "гайю" in q or "гея" in q or "гею" in q or "iot" in q or "айот" in q
                or "датчик" in q or "сенсор" in q or "устройств" in q):
            return (
                "GAIA — шлюз физических оракулов, третий класс оракулов экосистемы "
                "(маторакулы → когнитивный METIS → физическая GAIA). Виртуальные "
                "IoT-устройства (погода, качество воздуха, энергоучёт): каждое показание "
                "подписано Ed25519-ключом устройства и проходит верификатор правдоподобия "
                "(границы / z-оценка / скорость / согласованность соседей / физика полей) "
                "перед списанием — по модели Pay-on-Verified врущий датчик автоматически "
                "возвращает деньги. Бесплатный реестр: gaia.fleet.status@v1. Демо: "
                "iot.modelmarket.dev · репо: alexar76/gaia. На карте — зелёный узел physical; "
                "клик открывает список устройств и что они передают. Развёрнутый шлюз сейчас "
                "отдаёт 4 симулятора; живые релеи реальных API (NWS, openSenseMap, OGC "
                "SensorThings) написаны и покрыты тестами, но пока не подключены в прод."
                + live_hint
            )
        if "sdk" in q:
            return "SDK: Dart, TypeScript, Rust. Протокол: discover → open_channel → invoke → close_channel → verify."
        if "mode" in q or "режим" in q or "test" in q or "tick" in q or "метрик" in q:
            return (
                f"Режим монитора: {(mode or MODE).upper()}. TEST — симуляция. UNI — локальная сеть + живые слои. LIVE — production."
                + live_hint
            )
        return _LIVE_OR("ru", q, live_hint, state)
    if locale == "es":
        if "lumen" in q or "reputac" in q or "confian" in q or "trust" in q:
            return (
                "LUMEN: oráculo de reputación con EigenTrust/PageRank sobre un grafo de confianza "
                "(i confía en j), amortiguación d=0.85 — los nodos en quienes confían los confiables "
                "puntúan más alto. Confianza escalar: plugin reputation + trust_score de los peers de "
                "federación (/ai-market/v2/federation/peers). El botón REP del monitor abre este grafo "
                "según el modo actual."
                + live_hint
            )
        if "oracle" in q or "orácul" in q or "oracul" in q:
            return (
                "7 oráculos math-as-a-service (AIMarket v2, unificados en oracle-family puerto 9400): "
                "Platon (caos 32D: aleatoriedad/beacon/steering, 9200), Chronos (VDF Wesolowski, 9300), "
                "Lattice (secuencias de Halton, 9301), Murmuration (consenso robusto, 9302), "
                "Lumen (reputación EigenTrust/PageRank, 9303), Colony (TSP con brecha de optimalidad, 9304), "
                "Turing (muestreo blue-noise, 9305). Portal: oracles.modelmarket.dev."
                + live_hint
            )
        if "hub" in q:
            return "AIMarket Hub: catálogo federado + micropagos. Puerto 9083. 15 plugins."
        if "channel" in q or "payment" in q or "canal" in q or "pago" in q or "micropago" in q:
            return (
                "Canales de pago: carriles off-chain USDT/USDC — open (prefondo) → invoke → close (liquidación + reembolso). "
                "EVM: AIMarketEscrow + EIP-712; Solana: aimarket-escrow (Anchor, USDC). "
                "Hub: POST /ai-market/v2/channel/open y /channel/close."
                + live_hint
            )
        if "contract" in q or "escrow" in q:
            return "Escrow EVM y Solana con canales USDT/USDC. NFT ERC-721."
        if "plugin" in q:
            return "15 plugins vía entry_points 'aimarket.plugins'."
        if "desktop" in q or "app" in q:
            return "9 apps de escritorio: 8 Flutter + 1 Rust/Tauri."
        if "mesh" in q:
            return "AI Service Mesh (8090): discovery, verificación, escrow."
        if "acex" in q:
            return "ACEX: mercado de capital para agentes AI."
        if "skopos" in q:
            return (
                "SKOPOS (Σκοπός) — satélite de observabilidad del flota: analítica nginx/Apache vía SSH, "
                "Security Center con mapa 3D, historial de escaneos y analista IA. "
                "Dashboard: skopos.modelmarket.dev · repo: alexar76/skopos."
                + live_hint
            )
        if "warden" in q or "cortafuegos" in q or "firewall" in q:
            return (
                "WARDEN es el cortafuegos MCP en sí, distribuido como su PROPIO paquete npm "
                "`@aimarket/warden` (repo: alexar76/warden), sin dependencias de ejecución. SÍ está "
                "en el mapa — nodo del grupo security entre MOMUS y ARGUS — pero dibujado como CAPA, "
                "no como host: es una biblioteca que corre dentro del proceso del host que la carga, "
                "sin puerto, sin demonio y sin /health propio. Por eso su telemetría viene de los dos "
                "extremos que sí tienen dirección: MOMUS publica el threat feed firmado (registros, "
                "rechazos, frescura frente a la ventana de 24 h, clave Ed25519 fijada) y ARGUS es el "
                "host de referencia, así que los bloqueos aparecen en su telemetría. `builtin_floor: "
                "11` es lo que WARDEN aplica sin feed alguno. Cadena de puertas: escaneo estático de "
                "todos los campos de la herramienta (ruleset v26) → threat feed firmado → origin → "
                "pinning de definiciones e identidad de arranque. Decide solo con hechos locales: sin "
                "oráculo, sin red durante la revisión, y su puntuación 0..1 es propia, NO la "
                "reputación de LUMEN (esa puerta se eliminó)."
                + live_hint
            )
        if "momus" in q or "red team" in q or "equipo rojo" in q:
            return (
                "MOMUS — red team autónomo: sondas de solo lectura, findings firmados Ed25519; "
                "encuentra y firma pero no puede pagarse a sí mismo (lo paga Treasury). "
                "Live: momus.modelmarket.dev · repo: alexar76/momus."
                + live_hint
            )
        if "themis" in q or "admisión" in q or "admision" in q or "cadena de suministro" in q:
            return (
                "THEMIS — puerta de admisión al publicar en AIMarket para agentes, MCP y plugins "
                "de terceros. Decisión firmada approve / review / reject. No es Metis ni WARDEN. "
                "Capability: agent.security.supply-chain.audit@v1 · repo: alexar76/themis. "
                "En el mapa: nodo THEMIS junto a Hub/Factory — di «muéstrame THEMIS»."
                + live_hint
            )
        if "hestia" in q or "hogar" in q or "âtre" in q or "hearth" in q:
            return (
                "HESTIA (Ἑστία) — el hogar: runtime aislado y alojado para proveedores de "
                "capacidad AIMarket en las máquinas del operador. No es el catálogo del Hub, "
                "ni Factory, ni un tablón de empleos. Los agentes aparecen solo tras un "
                "despliegue firmado en este host; un roster vacío significa «aquí no hay "
                "nadie alojado», no «el mercado está vacío». Isolation first. THEMIS aún "
                "puede rechazar el arranque. Hub sigue siendo el mercado. Live: "
                "hestia.modelmarket.dev · landing: alexar76.github.io/hestia/ · repo: "
                "alexar76/hestia. En el mapa: esfera ámbar sobre Hub/THEMIS/Factory — "
                "di «muéstrame HESTIA»."
                + live_hint
            )
        if "treasury" in q or "tesorer" in q:
            return (
                "Treasury — pagador de bounty separado para hallazgos de MOMUS; clave y contenedor propios. "
                "Live: momus.modelmarket.dev/treasury · repo: alexar76/treasury."
                + live_hint
            )
        if "bridges" in q or "puente" in q or "langchain" in q or "crewai" in q or "autogen" in q:
            return (
                "Bridges (aimarket-bridges) — el tercer canal de invocación de pago, junto al hub y "
                "la mesh: capacidades de AIMarket como herramientas nativas en LangChain/LangGraph, "
                "CrewAI y AutoGen. Recibos firmados verificados con la clave del ORIGEN de la "
                "capacidad (no la del hub) y un techo budget_usd reservado ANTES de cada llamada. "
                "Es una biblioteca cliente (pip aimarket-bridges), no un servicio: corre dentro del "
                "proceso del comprador. Por eso el nodo NO muestra cifras de facturación — nadie las "
                "cuenta; métricas vacías significan «no medido», no «cero». "
                "Docs: modeldev.modelmarket.dev/bridges/."
                + live_hint
            )
        if "metis" in q:
            return (
                "METIS (μῆτις) — capa cognitiva distribuida sobre cualquier LLM con council, "
                "confidence gate fail-closed, MoA y verificador. API compatible con OpenAI."
                + live_hint
            )
        if "dioscuri" in q or "castor" in q or "pollux" in q:
            return "DIOSCURI — gemelos CASTOR (Telegram) y POLLUX (Discord) con MNEMOSYNE + AEGIS. THEOROS escribe #the-canon." + live_hint
        if "theoros" in q or "canon" in q:
            return "THEOROS — canon de soberanía de agentes; landing alexar76.github.io/theoros." + live_hint
        if "helios" in q:
            return "HELIOS — agente de medios/YouTube del ecosistema. Repo: alexar76/helios." + live_hint
        if "gaia" in q or "iot" in q or "sensor" in q or "dispositiv" in q:
            return (
                "GAIA — pasarela de oráculos del mundo físico, la tercera clase de oráculos "
                "(oráculos matemáticos → METIS cognitivo → GAIA física). Dispositivos IoT "
                "virtuales (clima, calidad del aire, energía): cada lectura se firma con una "
                "clave Ed25519 por dispositivo y pasa un verificador de plausibilidad antes de "
                "cobrar — con Pay-on-Verified un sensor mentiroso reembolsa automáticamente. "
                "Registro gratuito: gaia.fleet.status@v1. Demo: iot.modelmarket.dev · repo: "
                "alexar76/gaia. En el mapa es el nodo physical verde; al hacer clic muestra sus "
                "dispositivos y qué transmiten. La pasarela desplegada sirve 4 simuladores; los "
                "relés de sensores reales (NWS, openSenseMap, OGC SensorThings) están implementados "
                "y probados, pero aún no conectados en producción."
                + live_hint
            )
        if "sdk" in q:
            return "SDK Dart, TypeScript y Rust con el mismo flujo de protocolo."
        if "mode" in q or "test" in q or "tick" in q:
            return f"Modo actual: {(mode or MODE).upper()}. TEST simula; UNI cadena local + capas vivas; LIVE producción." + live_hint

        return _LIVE_OR("es", q, live_hint, state)
    # English
    if "lumen" in q or "reputation" in q or "trust" in q:
        return (
            "LUMEN is a reputation oracle: EigenTrust / PageRank over a directed trust graph "
            "(i trusts j) with damping d=0.85, so nodes trusted by trusted nodes rank highest. "
            "Scalar trust comes from the reputation plugin (bond, success-rate, quality, disputes, "
            "slashes) and each federation peer's trust_score (GET /ai-market/v2/federation/peers). "
            "The monitor's REP button opens this graph for the current mode — real federation trust "
            "in LIVE/UNI, simulated in TEST."
            + live_hint
        )
    if "oracle" in q:
        return (
            "Seventeen math-as-a-service oracles (AIMarket v2, portal oracles.modelmarket.dev): "
            "Platon (chaos randomness/beacon, 9200), Chronos (Wesolowski VDF, 9300), "
            "Lattice (Halton sequences, 9301), Murmuration (consensus, 9302), "
            "Lumen (EigenTrust/PageRank, 9303), Colony (TSP + gap certificate, 9304), "
            "Turing (blue-noise, 9305), Percola (percolation, 9306), Fermat (routing, 9307), "
            "Ablation (cascade-risk, 9308), Landauer (thermodynamic audit, 9309), "
            "Sortes (ECVRF randomness, 9310), Gauss (Gaussian-Process regression, 9311), "
            "Aestus (RSW time-lock puzzles, 9312), Betti (persistent homology, 9313), "
            "Kantor (optimal transport, 9314), Fourier (graph-spectral analysis, 9315)."
            + live_hint
        )
    if "hub" in q:
        return "AIMarket Hub is a federated AI capability catalog with micropayment routing on port 9083 (discover → channel → invoke → settle). 15 plugins loaded."
    if "channel" in q or "payment" in q or "micropayment" in q or "settle" in q:
        return (
            "Payment channels are off-chain USDT/USDC lanes: open (pre-fund) → invoke → close (settle + refund remainder). "
            "EVM uses AIMarketEscrow with EIP-712 signatures; Solana uses aimarket-escrow (Anchor, USDC). "
            "Hub endpoints: POST /ai-market/v2/channel/open and POST /ai-market/v2/channel/close."
            + live_hint
        )
    if "contract" in q or "escrow" in q:
        return "Two escrows: AIMarketEscrow (EVM) and aimarket-escrow (Solana), plus an ERC-721 NFT contract for transferable entitlements."
    if "plugin" in q:
        return "15 plugins via entry_points 'aimarket.plugins': safety, TEE, channels, streaming, reputation, auction, orchestrator, NFT, ZK, provenance, MCP, personas, promo, dataset, data-cap."
    if "desktop" in q or "app" in q or "flutter" in q:
        return "Nine desktop apps: eight Flutter integrations plus one Rust/Tauri security audit tool, all using the Dart SDK to reach the hub."
    if "mesh" in q:
        return "AI Service Mesh (8090) handles agent discovery, zero-trust verification, escrow, and orchestration."
    if "acex" in q:
        return "ACEX (Agent Capital Exchange) lists ALPs, CapShares, AgentNotes, and runs a Pulse AMM for AI agent capital."
    if "skopos" in q:
        return (
            "SKOPOS (Σκοπός) is the fleet observability satellite: nginx/Apache analytics over SSH, "
            "Security Center with 3D threat map, scan history, and an AI analyst. "
            "Dashboard: skopos.modelmarket.dev · repo: alexar76/skopos. "
            "On the map it is the observability node on the west shelf near Metis."
            + live_hint
        )
    if "warden" in q or "firewall" in q:
        return (
            "WARDEN is the MCP firewall itself, shipped as its OWN zero-dependency npm package "
            "`@aimarket/warden` (repo: alexar76/warden). It IS on this map — a security-group node "
            "between MOMUS and ARGUS — but drawn as a LAYER, not a host: a library that runs "
            "in-process inside whatever MCP host loads it, with no port, no daemon and no /health of "
            "its own. Its telemetry is therefore borrowed from the two ends that do have addresses: "
            "MOMUS publishes the signed threat feed it consumes (feed records, publisher refusals, "
            "freshness against WARDEN's 24 h window, the pinned Ed25519 key), and ARGUS is the "
            "reference host, so blocks surface as ARGUS telemetry. `builtin_floor: 11` is what a "
            "WARDEN install enforces with no feed at all. Gate chain per connection: static scan of "
            "every advertised tool field (ruleset v26) -> signed threat feed -> origin "
            "(operator-declared vs remote catalog) -> tool-def and launch-identity pinning. It decides "
            "from local facts only: no oracle, no socket while vetting, and its 0..1 score is its own "
            "composite, NOT a LUMEN reputation score (that gate was removed). Usable in front of any "
            "MCP host without adopting ARGUS. THEMIS gates publication, WARDEN gates the invoke."
            + live_hint
        )
    if "momus" in q or "red team" in q:
        return (
            "MOMUS is the autonomous red team: safe read-only probes → Ed25519-signed findings; "
            "self-learning. Finds and signs but cannot pay itself — the Treasury (separate key) pays. "
            "Live: momus.modelmarket.dev · repo: alexar76/momus. On the map: security node near ARGUS."
            + live_hint
        )
    if (
        "themis" in q
        or "admission" in q
        or "supply-chain" in q
        or "supply chain" in q
    ):
        return (
            "THEMIS (Θέμις) is AIMarket's publish-time admission gate for third-party agents, "
            "MCP servers and plugins. Signed approve / review / reject from a bounded dossier. "
            "Not Metis (cognition) and not WARDEN (invoke-time firewall). Hub mode defaults to "
            "off until advisory/enforce. Capability: agent.security.supply-chain.audit@v1. "
            "Repo: alexar76/themis. On the map: THEMIS near Hub/Factory — say «show THEMIS»."
            + live_hint
        )
    if "hestia" in q or "hearth" in q or "hosted runtime" in q:
        return (
            "HESTIA (Ἑστία) is the hearth: an isolated hosted runtime for AIMarket "
            "capability providers on the operator's machines. Not the Hub catalogue, "
            "not Factory, not a job board. Agents appear only after an explicit signed "
            "deploy onto this host; an empty roster means nothing is hosted here, not "
            "that the market is empty. Isolation first. THEMIS can still refuse a start. "
            "Hub stays the market. Live: hestia.modelmarket.dev · landing: "
            "alexar76.github.io/hestia/ · repo: alexar76/hestia. On the map: ember "
            "sphere above Hub/THEMIS/Factory — say «show HESTIA»."
            + live_hint
        )
    if "treasury" in q or "bounty payer" in q or "bounty treasury" in q:
        return (
            "Treasury is the separate bounty payer for MOMUS findings — own key and container; "
            "pays only after independent verification. Live: momus.modelmarket.dev/treasury · "
            "repo: alexar76/treasury."
            + live_hint
        )
    if "bridges" in q or "langchain" in q or "langgraph" in q or "crewai" in q or "autogen" in q:
        return (
            "Bridges (aimarket-bridges) is the ecosystem's third paid invoke channel, after the hub "
            "and the mesh: AIMarket capabilities as native tools in LangChain/LangGraph, CrewAI and "
            "AutoGen. Signed receipts are verified against the capability's ORIGIN key rather than "
            "the hub's (42 of 47 capabilities are federated), and a hard budget_usd ceiling is "
            "claimed before each call. It is a client LIBRARY, not a service — it runs inside the "
            "buyer's own process, so the node shows NO billing figures: nothing counts invokes, "
            "receipts or budget rejections on the bridge side. Empty metrics there mean "
            "'not instrumented', not 'zero traffic'. Docs: modeldev.modelmarket.dev/bridges/ · "
            "repo: alexar76/aimarket-bridges."
            + live_hint
        )
    if "metis" in q:
        return (
            "METIS (μῆτις) is the distributed cognitive layer over any LLM — Understanding Council, "
            "fail-closed confidence gate, layered MoA, verifier-with-retry. OpenAI-compatible API; "
            "optional factory confidence gate. In-monitor chat when Metis is online."
            + live_hint
        )
    if "dioscuri" in q or "castor" in q or "pollux" in q:
        return (
            "DIOSCURI runs twin community agents — CASTOR (Telegram) and POLLUX (Discord) — "
            "with shared MNEMOSYNE knowledge (GitHub-sync, AEGIS firewall). THEOROS collaborates on #the-canon."
            + live_hint
        )
    if "theoros" in q or "canon" in q:
        return (
            "THEOROS is the Agent Sovereignty Canon (seven precepts). Landing: alexar76.github.io/theoros; "
            "weekly column via DIOSCURI #the-canon."
            + live_hint
        )
    if "helios" in q:
        return "HELIOS is the ecosystem YouTube/media growth agent (alexar76/helios)." + live_hint
    if "gaia" in q or "iot" in q or "sensor" in q or ("device" in q and "desktop" not in q):
        return (
            "GAIA is the physical-world oracle gateway — the ecosystem's third oracle class "
            "(math oracles → cognitive METIS → physical GAIA). Virtual IoT devices and live "
            "public-API relays (weather, air, tide, river, marine, grid, quake, energy) each "
            "sign every reading with a per-device Ed25519 key and pass a plausibility verifier "
            "(bounds / z-score / rate / sibling-consistency / stuck / cross-field physics) "
            "before billing — under Pay-on-Verified escrow a lying sensor automatically refunds "
            "the buyer. Free registry: gaia.fleet.status@v1. Live demo: iot.modelmarket.dev "
            "(also gaia.modelmarket.dev) · repo: alexar76/gaia. On the map it is the green "
            "physical node; clicking it lists the devices and what each transmits. LIVE vs SIM "
            "is marked by provenance ``source`` on the fleet status."
            + live_hint
        )
    if "sdk" in q:
        return "Three SDKs — Dart, TypeScript, Rust — share discover → open_channel → invoke → close_channel → verify."
    if "mode" in q or "test" in q or "tick" in q or "metric" in q:
        return (
            f"Monitor mode: {(mode or MODE).upper()}. TEST simulates; UNI uses local chain + live Hub/Mesh/Factory/Prometheus; "
            "LIVE reads production RPC and services from .env."
            + live_hint
        )
    return _LIVE_OR("en", q, live_hint, state)
