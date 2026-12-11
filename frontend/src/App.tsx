import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useI18n } from './i18n';
import EcosystemGraph from './components/EcosystemGraph';
import EcosystemGraph2D from './components/EcosystemGraph2D';
import MetricsPanel from './components/MetricsPanel';
import NodeDetail from './components/NodeDetail';
import ArgusRun from './components/ArgusRun';
import HephaestusRuns from './components/HephaestusRuns';
import AIAssistant from './components/AIAssistant';
import ReputationGraph from './components/ReputationGraph';
import TransactionFlow from './components/TransactionFlow';
import ChainScanner from './components/ChainScanner';
import ControlBar from './components/ControlBar';
import ProviderEvents from './components/ProviderEvents';
import KnockingPanel from './components/KnockingPanel';
import CryptoNotice from './components/CryptoNotice';
import MobileDock, { type MobileSheet } from './components/MobileDock';
import { useIsMobile } from './hooks/useIsMobile';
import { useKeyboardInset } from './hooks/useKeyboardInset';
import { apiUrl } from './api';
import { establishMonitorSession, monitorAuthHeaders } from './monitorAuth';
import { useMonitorState } from './hooks/useMonitorState';
import {
  otherRealmMapUrl,
  paintedMonitorMode,
  type MonitorMode,
  type RealmLinks,
} from './lib/realmModeNav';
import { pendingHubsFrom } from './lib/pendingHubs';
import { canExpand, neighborhoodNodes, newLazyNodes } from './lib/federationLayout';
import { useWindowedMap } from './hooks/useWindowedMap';
import type { MapPointer } from './lib/mapWindow';
import { productDisplayState } from './lib/productDisplay';

/** One settlement tier of the Treasury balance.
 *
 * The three states are deliberately distinct and must stay that way in the UI:
 *   ok             something measured this — figures may be rendered
 *   unreachable    the source is down — render NO figures, not even a stale one
 *   not_connected  nothing is deployed — we never asked, so there is no zero to show
 *
 * `simulated` (UNI: the loop runs, no value moves) and `synthetic` (TEST mode: the figures are
 * invented) are labels a figure can never be shown without.
 */
export interface TreasuryTier {
  tier: string;
  label: string;
  state: 'ok' | 'unreachable' | 'not_connected';
  measured?: boolean;
  simulated?: boolean;
  synthetic?: boolean;
  read_at?: string;
  source?: string;
  detail?: string;
  errors?: string[];
  settlement_mode?: string | null;
  // UNI
  balance_usd?: number | null;
  reserved_usd?: number | null;
  available_usd?: number | null;
  transactions?: number | null;
  // BASE
  chain?: string;
  chain_id?: number;
  address?: string;
  eth?: number | null;
  usdc?: number | null;
  usdc_token?: string;
  deployed?: boolean | null;
  payout_optin_required?: boolean;
  explorer?: string;
  // SOLANA
  account?: string | null;
  sol?: number | null;
}

const EMPTY_NODES: EcoNode[] = [];
const EMPTY_LINKS: EcoLink[] = [];

export interface EcoNode {
  id: string;
  /** Which of OUR nodes this is, resolved by the hub from the operator's pinned seed
   *  list — never from anything the peer says about itself. Absent for strangers. */
  canonical_id?: string;
  label: string;
  group: string;
  icon: string;
  description: string;
  metrics: Record<string, number>;
  status: 'active' | 'idle' | 'error' | 'unknown' | 'offline' | 'disabled' | 'pending';
  color?: string;
  role?: string;
  galaxy?: string;
  /** Which federation Hub this node belongs to (catalog / settle / peer). */
  hub?: { id: string; label: string; url?: string };
  /** Distance from THIS deployment: 0 ours, 1 a hub we federate with, 2 reached through it. */
  hop?: number;
  /** For a hop-2 node: the hub whose constellation it belongs to. */
  parent_id?: string;
  position: { x: number; y: number; z: number };
  children?: { id: string; label: string; url?: string; category?: string }[];
  collaboration?: { id: string; label: string; role?: string; url?: string; repo?: string; active?: boolean };
  url?: string;
  /** An advertised address that only resolves inside its own operator's network — shown as
   *  text, never as a link (see backend/node_identity.py). */
  url_internal?: string;
  /** The address this node's numbers were polled from — differs from `url` when one host
   *  serves two realms, which is exactly when the reader needs to know. */
  source_url?: string;
  /** `source_url` is the host's shared service, not one declared for this realm. */
  source_shared?: boolean;
  /** A UNI-scenario FIXTURE: a node the simulation invented, with no service behind it.
   *  Painted with a SIMULATED badge, and never with an address or a metric — see
   *  backend/universe_hub_spawner.py, which used to hand these both. */
  simulated?: boolean;
  /** Why this node is a fixture, in one clause. Localized text wins over it. */
  simulated_note?: string;
  detail?: { first_seen?: string; discoverer?: string; note?: string };
  /** A seller running the eSIM operator kit (backend/hub_discovery.esim_operator_node): its
   *  mode and catalogue from its own /agents/healthz, deliveries from our hub's catalogue
   *  (buyers' signed receipts). `null` = the seller did not say. */
  esim?: {
    product_id?: string;
    demo?: boolean | null;
    selling?: boolean | null;
    refunds?: 'automatic' | 'operator' | null;
    catalog?: 'live' | 'snapshot' | null;
    offers?: number | null;
    countries?: number | null;
    deliveries_30d?: { confirmed?: number; distinct_buyers?: number; refunded?: number };
    site?: string;
    kit_url?: string;
  };
  /** What this node says it has ON CHAIN — its escrow, its settlement wallet, the
   *  settlement token — as published in its hub's signed well-known and re-exported by
   *  whoever knows it. `verified` on an entry means THIS monitor asked the chain and the
   *  address holds code (a contract) or has transacted (a wallet); false means it does
   *  not, or that it lives on a chain this monitor cannot read. Never rendered as
   *  confirmed without that flag — an address in a monospace font reads as a fact. */
  contracts?: {
    chain?: string;
    chain_id?: number;
    network?: string;
    explorer?: string;
    testnet?: boolean;
    simulated?: boolean;
    verified?: boolean;
    entries: {
      role: string;
      name?: string;
      address: string;
      explorer?: string;
      note?: string;
      verified?: boolean;
      reason?: string;
      contract?: boolean;
      txs_sent?: number;
      scan_url?: string;
    }[];
  };
  trusted?: boolean;
  categories?: string[];
  community_links?: Record<string, string>;
  /** Agents the factory built and shipped — economy participants, not catalog rows. */
  factory_agents_live?: {
    stale?: boolean;
    agents?: {
      agent_id: string;
      name: string;
      product_id?: string;
      sdk?: string;
      version?: string;
      public_url?: string;
      status: string;
      verified?: boolean;
      age_sec?: number;
      capabilities_used?: string[];
      invokes_total?: number;
      invokes_24h?: number;
      spend_usd_total?: number;
      spend_usd_24h?: number;
      errors_24h?: number;
    }[];
    summary?: {
      agents_total?: number;
      agents_live?: number;
      invokes_total?: number;
      spend_usd_total?: number;
      sdks?: Record<string, number>;
      capabilities?: Record<string, number>;
    };
  };
  dioscuri_live?: {
    version?: string;
    uptime_sec?: number;
    dry_run?: boolean;
    telegram?: boolean;
    discord?: boolean;
    theoros_active?: boolean;
    kb_chunks?: number;
    kb_repos?: number;
    kb_last_sync?: string | null;
    kb_sync_ok?: boolean;
    social?: {
      discord_members?: number;
      telegram_members?: number;
      twitter_followers?: number;
      cached_at?: string | null;
      stale?: boolean;
    };
  };
  helios_live?: {
    version?: string;
    uptime_sec?: number;
    dry_run?: boolean;
    queue_pending?: number;
    subscribers?: number;
    views?: number;
    videos?: number;
    cached_at?: string | null;
    stale?: boolean;
    channel_title?: string;
  };
  youtube_url?: string;
  links?: Record<string, string>;
  /**
   * The WARDEN layer's borrowed telemetry.
   *
   * WARDEN is a library with no host, so none of this comes from WARDEN itself: the feed side is
   * read from the publisher (MOMUS) and the enforcement side surfaces as ARGUS telemetry. Naming
   * that here so a reader of this type never mistakes it for a poll of the firewall.
   */
  warden_live?: {
    /** Publisher endpoint the numbers came from, or "unreachable". */
    feed?: string;
    feed_url?: string;
    /** Records the signed feed currently publishes (0 is a normal, quiet state). */
    records?: number;
    /** Patterns the publisher REFUSED to publish, with the first reason. */
    refused?: number;
    first_refusal?: string | null;
    /** A signature is present. NOT "verified" — verification happens in the consuming host. */
    signed?: boolean;
    age_ms?: number | null;
    /** Whether a consuming WARDEN would still accept the document (24 h window). */
    accepted_by_freshness?: boolean;
    publisher_key?: string | null;
    /** What an install enforces with no feed at all. */
    builtin_floor?: number;
    ruleset_version?: string;
    verified_by?: string;
  };
  /** Hub-owned, dossier-free publish admission telemetry. */
  themis_live?: {
    mode?: 'off' | 'advisory' | 'enforce' | string;
    configured?: boolean;
    simulated?: boolean;
    capability_id?: string;
    latest?: {
      decision?: 'approve' | 'review' | 'reject' | null;
      score?: number | null;
      risk_tier?: string | null;
      metis_status?: string;
      capability_id?: string;
      product_id?: string;
      created_at?: string;
    } | null;
    recent?: {
      audit_id?: string;
      capability_id?: string;
      publisher_id?: string;
      decision?: 'approve' | 'review' | 'reject' | null;
      score?: number | null;
      risk_tier?: string | null;
      metis?: { status?: string };
    }[];
  };
  /**
   * What the Solidity touchstone knows — identity, memo store, allowlisted advisory
   * cards. There is deliberately no verdict field: a PASS/REVIEW/FAIL belongs to one
   * signed pack from one paid scan, and the monitor never runs one.
   */
  basanos_live?: {
    console_url?: string;
    version?: string | null;
    capability_id?: string | null;
    provider_pubkey?: string | null;
    role?: string | null;
    not?: string[];
    intel_enabled?: boolean;
    memos?: {
      total?: number;
      hits?: number;
      exploration?: number | null;
      lessons?: string[];
    };
    intel?: {
      enabled?: boolean;
      cards?: number;
      learned_pairs?: number;
      category_scores?: Record<string, number>;
      recent_cards?: {
        id?: string;
        category?: string;
        source?: string;
        severity?: string | number | null;
        ingested_at?: string | number | null;
      }[];
    };
  };
  /**
   * What the hearth is actually hosting — public roster only. An empty list is
   * idle, not an empty market; agents appear only after an explicit deploy.
   */
  /** HISTOR, the MCP transparency log: counts keep the window the service publishes them under. */
  histor_live?: {
    version?: string | null;
    store?: string | null;
    crawl_running?: boolean;
    last_crawl_error?: string | null;
    tree_size?: number | null;
    root_hash?: string | null;
    sth_at?: string | null;
    last_run_finished?: string | null;
    last_run_error?: string | null;
    registry_servers?: number | null;
    registry_endpoints?: number | null;
    attempted?: number | null;
    answered_ok?: number | null;
    auth_required?: number | null;
    pinned?: number | null;
    block_tier?: number | null;
    changes?: { last24h?: number | null; last7d?: number | null; last30d?: number | null };
    not?: string[];
  };
  dynamis_live?: {
    version?: string | null;
    /** DYNAMIS fee as a share of the buyer price, in basis points. */
    fee_bps?: number | null;
    payments?: string | null;
    dashboard_url?: string;
    market_url?: string;
    not?: string[];
    providers?: {
      id: string;
      name?: string;
      status?: string;
      site?: string;
      os?: string;
      engine?: string;
      gpu?: string;
      vram_gb?: number | null;
      bandwidth_gbs?: number | null;
      unified?: boolean;
      tok_s?: number | null;
      price_per_m?: number | null;
      reserved?: boolean;
      pilot?: boolean;
      url?: string;
      models?: { id: string; kind?: string; loaded?: boolean }[];
    }[];
  };
  hestia_live?: {
    console_url?: string;
    /** The operator's agent catalogue on the hearth: purpose, reach, limits, source and its SHA-256. */
    catalogue_url?: string;
    /** Agents in that catalogue, and how many of them run on the hearth with exactly that code. */
    published?: number;
    published_matching?: number;
    version?: string | null;
    runtime?: string | null;
    service?: string | null;
    hearth?: string | null;
    not?: string[];
    tenants?: {
      slug?: string;
      status?: string;
      capability_id?: string;
      name?: string;
      public_url?: string;
      /** Whose agent it is: the hearth operator's own, or an admitted owner's (HESTIA owners). */
      owner?: { kind?: string; label?: string };
      /** SHA-256 of the handler the hearth runs for it (the public roster's handler_sha256). */
      handler_sha256?: string;
      /** 'published': exactly the catalogue's source; 'differs': the catalogue has other code. */
      code?: 'published' | 'differs';
    }[];
  };
  chat?: boolean;
  metis_live?: {
    version?: string;
    service?: string;
    cluster_nodes?: number;
    cluster?: { id?: string; url?: string; status?: string; healthy?: boolean }[];
    knowledge_entries?: number;
    open_circuit_breakers?: number;
  };
  skopos_live?: {
    version?: string;
    database?: string;
    log_parsers?: string[];
    servers_monitored?: number;
    requests_total?: number;
    security_score?: number;
  };
  argus_live?: {
    economy?: string;
    mode?: string;
    model?: string;
    version?: string;
    uptime_sec?: number;
    wallet?: string;
  };
  argus_roster?: {
    active?: number;
    total?: number;
    economy_on?: number;
  };
  gaia_live?: {
    version?: string;
    service?: string;
    device_count?: number;
    online?: number;
    live_relays?: number;
    simulated?: boolean;
    devices_shown?: number;
    devices_total?: number;
    devices?: {
      id: string;
      model?: string;
      site?: string;
      firmware?: string;
      fields?: { name: string; unit?: string }[];
      online?: boolean;
      fault?: string;
      readings_recorded?: number;
      source?: string | null;
      live?: boolean;
    }[];
  };
  atlas_live?: {
    version?: string;
    service?: string;
    status?: string;
    stale?: boolean;
    station_count?: number;
    online?: number;
    live?: number;
    sim?: number;
    quake_count?: number;
    layers?: string[];
    embed_url?: string;
    map_url?: string;
    stations?: {
      id: string;
      layer?: string;
      label?: string;
      place?: string;
      online?: boolean;
      mode?: string;
      live?: boolean;
      source?: string | null;
      lat?: number;
      lon?: number;
      headline?: string;
      values?: Record<string, number | string>;
    }[];
    quakes?: {
      id?: string;
      lat?: number;
      lon?: number;
      magnitude?: number;
      depth_km?: number;
      place?: string;
    }[];
  };
  onchain?: {
    network?: string;
    chain_id?: number;
    address?: string;
    explorer?: string;
    kind?: string;
    mock?: boolean;
  };
  momus_live?: {
    version?: string;
    service?: string;
    provider?: { provider?: string; model?: string; reachable?: boolean | null };
    prod?: boolean;
    crypto_enabled?: boolean;
    self_attack?: boolean;
    scanner_pubkey?: string;
    holds_treasury_key?: boolean;
    targets?: string[];
    finding_counts?: Record<string, number>;
    findings?: {
      finding_id?: string;
      target?: string;
      target_kind?: string;
      probe?: string;
      category?: string;
      severity?: string;
      outcome?: string;
      status?: string;
      title?: string;
      status_code?: number | null;
      signed?: boolean;
    }[];
    intel?: {
      cards_total?: number;
      category_scores?: Record<string, number>;
      learned_pairs?: number;
      intel_enabled?: boolean;
    };
    settlement?: {
      mode?: string;
      reason?: string;
      simulated?: boolean;
      moves_real_value?: boolean;
      chain?: string;
    };
    corpus?: {
      backend?: string;
      total_findings?: number;
      recurring?: number;
      scans?: number;
      by_severity?: Record<string, number>;
      by_status?: Record<string, number>;
    };
  };
  treasury_live?: {
    version?: string;
    treasury_pubkey?: string;
    crypto_enabled?: boolean;
    prod?: boolean;
    /** false = the public audit surface is down: pubkey + counters are hidden, tiers still render. */
    health_online?: boolean;
    /** TEST mode — every figure in this block is invented, and says so. */
    synthetic?: boolean;
    external_verifiers?: number;
    counts?: { paid?: number; held?: number; refused?: number };
    ledger?: { kind?: string; state?: string; severity?: string; amount_usd?: number; finding_id?: string }[];
    tiers?: TreasuryTier[];
  };
  /**
   * aimarket-bridges — the third paid invoke channel, and the only one nothing counts.
   *
   * Every field here is shaped so the panel cannot accidentally state a measurement it does not
   * have. `counters` carries ONLY the counters that were actually reported, so a name absent from
   * it is unmeasured — the panel renders "—", never 0. `spend_usd` is deliberately outside
   * `metrics` so an amount can never reach the metric strip, which has nowhere to print the
   * settlement mode beside it.
   */
  logos_live?: Record<string, unknown>;
  bridges_live?: {
    /** false = no figures exist at all; the panel explains which of the three reasons applies. */
    instrumented?: boolean;
    /** 'no-telemetry-endpoint' | 'unreachable' | 'no-counters' — never interchangeable. */
    reason?: string | null;
    package?: string;
    frameworks?: string[];
    version?: string | null;
    service?: string | null;
    telemetry_url?: string | null;
    /** Only measured counters appear. A missing key means nobody counted it, not zero. */
    counters?: Record<string, number>;
    unmeasured?: string[];
    /** Rendered ONLY beside `settlement`. null = no counter reports an amount. */
    spend_usd?: number | null;
    settlement?: {
      mode?: string | null;
      moves_real_value?: boolean;
      simulated?: boolean;
      /** false = the payload never said; we default to simulated and label it as a default. */
      declared?: boolean;
    };
    window?: string | null;
  };
}

export interface EcoLink {
  source: string;
  target: string;
  label: string;
}

export interface TxEvent {
  id: string;
  ts: string;
  agent: string;
  action: string;
  target: string;
  amount: number;
  token: string;
  /** A hub free-trial call (sandbox visitor, price 0): shown as "trial", not as a blank. */
  trial?: boolean;
}

export interface Transaction {
  id: string;
  from: string;
  to: string;
  amount: number;
  token: string;
  ts: string;
}

export interface EcosystemState {
  tick: number;
  ts: string;
  nodes: EcoNode[];
  links: EcoLink[];
  events: TxEvent[];
  transactions: Transaction[];
  channels: { id: string; agent: string; amount: number; token: string; status: string; ts: string }[];
  summary: {
    total_invocations_24h: number;
    total_volume_usd: number;
    active_channels: number;
    tvl_usd: number;
    agents_online: number;
    apps_online: number;
    tps_solana: number;
    gas_gwei: number;
    block_number?: number;
    onchain_tx_count?: number;
    mode: string;
    tick: number;
    blockchain_ready?: boolean;
    products_created?: number;
    entities_total?: number;
    evm_rpc?: string;
    usdt_contract?: string;
    scenario_phase?: string;
    /** Why this realm's simulated economy is not transacting, if it is not. */
    economy_stalled?: string;
    buyer_rounds?: number;
    buyer_purchases_total?: number;
  };
  scenario?: {
    phase: string;
    phase_progress: number;
    phase_color: string;
    tick_count: number;
    funding_total: number;
    hub_count: number;
    buyer_rounds: number;
  };
  funding_events?: Array<{
    id: string;
    amount: number;
    token: string;
    source: string;
    tx_hash: string;
    ts: string;
    total_funding: number;
    round: number;
  }>;
  layer_errors?: string[];
}

function isMonitorMode(v: string): v is MonitorMode {
  return v === 'test' || v === 'real' || v === 'universe';
}

export default function App() {
  const { t } = useI18n();
  const isMobile = useIsMobile();
  useKeyboardInset();
  const [mode, setMode] = useState<MonitorMode | null>(null);
  const [selectedNode, setSelectedNode] = useState<EcoNode | null>(null);
  const [resetViewRequest, setResetViewRequest] = useState(0);
  const [showAI, setShowAI] = useState(false);
  const [showReputation, setShowReputation] = useState(false);
  const [showTx, setShowTx] = useState(true);
  const [showScanner, setShowScanner] = useState(false);
  // Which address the scanner should open on. Set when a node card's declared escrow or
  // wallet is clicked; cleared when the scanner closes, so the topbar button still opens
  // on the block list.
  const [scanAddress, setScanAddress] = useState<string | null>(null);
  const [showKnocking, setShowKnocking] = useState(false);
  const [showProviders, setShowProviders] = useState(false);
  const [mobileSheet, setMobileSheet] = useState<MobileSheet>('none');
  const [theme, setTheme] = useState<'cyan' | 'magenta' | 'green'>('cyan');
  const [pulseIntensity, setPulseIntensity] = useState(1.0);
  // Ecosystem crypto switch (server config) — drives the "blockchain disabled" badge.
  const [cryptoEnabled, setCryptoEnabled] = useState<boolean | null>(null);
  const [authToken, setAuthToken] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authFailed, setAuthFailed] = useState(false);
  // Where the *other* realm lives. Keyed off the server's own ALIEN_MODE: LIVE and UNI
  // are separate processes, so the ControlBar must navigate rather than paint this
  // backend's bubble numbers as live money.
  const [realmLinks, setRealmLinks] = useState<RealmLinks | null>(null);
  const [lazyNodes, setLazyNodes] = useState<EcoNode[]>([]);
  const [lazyLinks, setLazyLinks] = useState<EcoLink[]>([]);
  const expandedHubs = useRef(new Set<string>());

  const { state: observedState, connectionError } = useMonitorState(mode);
  const state = useMemo(() => observedState ? productDisplayState(observedState) : observedState,
    [observedState]);
  const paintedMode = mode ? paintedMonitorMode(mode, realmLinks) : null;
  const graphState = useMemo<EcosystemState | null>(() => {
    if (!state || (!lazyNodes.length && !lazyLinks.length)) return state;
    const extraNodes = newLazyNodes(state.nodes, lazyNodes);
    const linkKeys = new Set(state.links.map((link) => `${link.source}|${link.target}`));
    const extraLinks = lazyLinks.filter((link) => !linkKeys.has(`${link.source}|${link.target}`));
    return productDisplayState({ ...state, nodes: [...state.nodes, ...extraNodes], links: [...state.links, ...extraLinks] });
  }, [state, lazyNodes, lazyLinks]);

  // Past the server's size threshold the tick no longer carries the graph — see
  // lib/mapWindow. Below it this is a pass-through and nothing extra is fetched.
  const tickNodes = graphState?.nodes ?? EMPTY_NODES;
  const tickLinks = graphState?.links ?? EMPTY_LINKS;
  const mapPointer = (graphState as unknown as { map?: MapPointer } | null)?.map ?? null;
  const windowedMap = useWindowedMap(tickNodes, tickLinks, mapPointer);
  const mapState = useMemo<EcosystemState | null>(
    () => (graphState
      ? productDisplayState({ ...graphState, nodes: windowedMap.nodes, links: windowedMap.links })
      : graphState),
    [graphState, windowedMap.nodes, windowedMap.links],
  );
  // What is on the map right now, readable from the expansion callback without making it —
  // and with it the graph's onNodeClick — a new function on every WebSocket tick.
  const graphNodesRef = useRef<EcoNode[]>([]);
  graphNodesRef.current = graphState?.nodes ?? [];
  const graphKey = mode ?? 'loading';
  // 2D emergency map only with ?safe=1 — same full 3D path for Chrome, Samsung Internet, etc.
  const show2dGraph =
    typeof window !== 'undefined'
    && new URLSearchParams(window.location.search).get('safe') === '1'
    && !!state?.nodes?.length;

  // Sync UI mode with server default (ALIEN_MODE) once — never override user toggles via polling.
  useEffect(() => {
    fetch(apiUrl('/api/health'))
      .then((r) => r.json())
      .then((d) => {
        if (typeof d?.crypto_enabled === 'boolean') setCryptoEnabled(d.crypto_enabled);
        if (d?.realm_links) setRealmLinks(d.realm_links as RealmLinks);
        if (d?.mode && isMonitorMode(d.mode)) {
          setMode(d.mode);
        } else {
          setMode('universe');
        }
      })
      .catch(() => setMode('universe'));
  }, []);

  const handleMonitorLogin = useCallback(async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const token = authToken.trim();
    if (!token || authBusy) return;
    setAuthBusy(true);
    setAuthFailed(false);
    try {
      const ok = await establishMonitorSession(token);
      setAuthToken('');
      setAuthFailed(!ok);
    } catch {
      setAuthFailed(true);
    } finally {
      setAuthBusy(false);
    }
  }, [authBusy, authToken]);

  const expandFederationNode = useCallback(async (node: EcoNode) => {
    // Only a hub HAS a neighborhood, and only a first-hop one may be opened. Expanding
    // whatever was clicked hung second-hop suns off satellites that federate with nobody;
    // expanding a second hop would walk a cyclic graph with no end.
    if (mode !== 'real' || !canExpand(node)) return;
    const hubUrl = (node.url ?? '').replace(/\/$/, '');
    if (expandedHubs.current.has(hubUrl)) return;
    expandedHubs.current.add(hubUrl);
    try {
      const response = await fetch(
        apiUrl(`/api/federation/neighborhood?hub_url=${encodeURIComponent(hubUrl)}&limit=2000`),
        { headers: monitorAuthHeaders(), credentials: 'same-origin' },
      );
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const neighbors = Array.isArray(payload?.neighbors) ? payload.neighbors : [];
      const nodes = neighborhoodNodes(node, neighbors, graphNodesRef.current);
      setLazyNodes((current) => [...current, ...nodes]);
      setLazyLinks((current) => [
        ...current,
        ...nodes.map((child) => ({ source: node.id, target: child.id, label: 'lazy neighbor' })),
      ]);
    } catch {
      expandedHubs.current.delete(hubUrl);
    }
  }, [mode]);

  const handleNodeClick = useCallback(
    (node: EcoNode) => {
      setSelectedNode(node);
      void expandFederationNode(node);
      if (isMobile) {
        setMobileSheet('node');
        setShowAI(false);
        setShowReputation(false);
      }
    },
    [isMobile, expandFederationNode],
  );

  const focusNodeById = useCallback(
    (nodeId: string) => {
      const node = graphState?.nodes?.find((n) => n.id === nodeId);
      if (!node) return;
      setSelectedNode(node);
      // Focusing a hub pulls its neighbourhood in, exactly as clicking it does. The AI
      // navigator and a `?node=` deep link went through here and got a camera move onto a
      // hub with nothing around it, while the same hub clicked by hand grew a system.
      void expandFederationNode(node);
      if (isMobile) {
        setMobileSheet('node');
      }
    },
    [graphState?.nodes, isMobile, expandFederationNode],
  );

  // A `?node=` deep link is applied ONCE, as soon as that node exists. The graph is re-parsed
  // on every WebSocket tick; without this guard the panel reopened on every tick and a visitor
  // arriving from the landing could never leave it.
  const deepLinkApplied = useRef(false);
  useEffect(() => {
    if (deepLinkApplied.current || !state?.nodes?.length) return;
    const params = new URLSearchParams(window.location.search);
    const nodeId = params.get('node');
    if (!nodeId) {
      deepLinkApplied.current = true;
      return;
    }
    if (!graphState?.nodes?.some((n) => n.id === nodeId)) return; // not drawn yet; next tick
    deepLinkApplied.current = true;
    focusNodeById(nodeId);
    params.delete('node');
    const rest = params.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${rest ? `?${rest}` : ''}${window.location.hash}`);
  }, [state?.nodes, graphState?.nodes, focusNodeById]);

  const handleCloseNode = useCallback(() => {
    setSelectedNode(null);
    setMobileSheet((s) => (s === 'node' ? 'none' : s));
  }, []);

  const handleResetView = useCallback(() => {
    setSelectedNode(null);
    setMobileSheet('none');
    setResetViewRequest((request) => request + 1);
  }, []);

  const handleToggleAI = useCallback(() => {
    setShowAI((prev) => {
      const next = !prev;
      if (next) {
        setShowReputation(false); // mutually exclusive — shares the AI panel anchor
        setShowKnocking(false);
        if (isMobile) {
          setMobileSheet('ai');
          setShowTx(false);
        }
      }
      return next;
    });
  }, [isMobile]);

  const handleToggleReputation = useCallback(() => {
    setShowReputation((prev) => {
      const next = !prev;
      if (next) {
        setShowAI(false); // mutually exclusive — shares the AI panel anchor
        setShowKnocking(false);
        if (isMobile) {
          setMobileSheet('reputation');
          setShowTx(false);
        }
      } else if (isMobile) {
        setMobileSheet((s) => (s === 'reputation' ? 'none' : s));
      }
      return next;
    });
  }, [isMobile]);

  const handleToggleTx = useCallback(() => {
    setShowTx((prev) => {
      const next = !prev;
      if (isMobile && next) {
        setMobileSheet('tx');
        setShowAI(false);
        setShowReputation(false);
      }
      return next;
    });
  }, [isMobile]);

  // The scanner is a full right-hand panel; on desktop it shares that anchor with AI and
  // Reputation, so opening it closes them. On mobile it is its own fixed sheet.
  const handleToggleScanner = useCallback(() => {
    setShowScanner((prev) => {
      const next = !prev;
      if (next) {
        setShowAI(false);
        setShowReputation(false);
        setShowKnocking(false);
        if (isMobile) setMobileSheet('none');
      }
      return next;
    });
  }, [isMobile]);

  const handleToggleKnocking = useCallback(() => {
    setShowKnocking((prev) => {
      const next = !prev;
      if (next) {
        setShowAI(false);
        setShowReputation(false);
        if (isMobile) {
          setShowTx(false);
        }
      }
      return next;
    });
  }, [isMobile]);

  const knockingCount = useMemo(
    () => (paintedMode === 'real' ? pendingHubsFrom(graphState?.nodes).length : 0),
    [paintedMode, graphState?.nodes],
  );

  const handleMobileSheet = useCallback(
    (sheet: MobileSheet) => {
      setMobileSheet(sheet);
      if (sheet === 'none') {
        setShowAI(false);
        setShowReputation(false);
        setShowTx(false);
        setShowKnocking(false);
        return;
      }
      if (sheet === 'ai') {
        setShowAI(true);
        setShowReputation(false);
        setShowTx(false);
        return;
      }
      if (sheet === 'reputation') {
        setShowReputation(true);
        setShowAI(false);
        setShowTx(false);
        return;
      }
      if (sheet === 'tx') {
        setShowTx(true);
        setShowAI(false);
        setShowReputation(false);
        return;
      }
      if (sheet === 'node' && !selectedNode) {
        setMobileSheet('none');
      }
      if (sheet === 'controls') {
        setShowAI(false);
        setShowReputation(false);
        setShowTx(false);
      }
    },
    [selectedNode],
  );

  const handleModeChange = useCallback((newMode: MonitorMode) => {
    const url = otherRealmMapUrl(newMode, realmLinks);
    if (url) {
      window.location.assign(url);
      return;
    }
    if (newMode === 'real' && realmLinks?.realm === 'uni') return;
    if (newMode === 'universe' && realmLinks?.realm === 'live') return;
    setMode(newMode);
  }, [realmLinks]);

  const themeColor = {
    cyan: '#00f0ff',
    magenta: '#ff00ff',
    green: '#00ff88',
  }[theme];

  return (
    <div className="relative w-full min-h-dvh h-dvh bg-alien-bg overflow-hidden">
      {/* Grid background */}
      <div className="absolute inset-0 grid-bg opacity-40 pointer-events-none" />

      {/* Scan line effect */}
      <div className="scan-line" />

      {state?.layer_errors?.some((e) => /prometheus/i.test(e)) && (
        <div
          className="absolute top-2 left-1/2 z-30 max-w-[92vw] -translate-x-1/2 rounded-sm border border-amber-500/40 bg-amber-950/80 px-3 py-1.5 text-center text-[11px] font-mono text-amber-200/90 md:top-3 md:text-xs"
          role="status"
        >
          {t('monitor.prometheusDegraded')}
        </div>
      )}

      {/* A realm whose buyer cannot buy has no economy, and that is a headline, not a log
          line. The UNI bubble spent ten days with its simulated buyer refused at
          channel/open every round — visible only as one 400 in the container log. */}
      {state?.summary?.economy_stalled && (
        <div
          className="absolute top-2 left-1/2 z-30 max-w-[92vw] -translate-x-1/2 rounded-sm border border-red-500/40 bg-red-950/80 px-3 py-1.5 text-center text-[11px] font-mono text-red-200/90 md:top-3 md:text-xs"
          role="status"
          title={state.summary.economy_stalled}
        >
          {t('monitor.economyStalled')} · {state.summary.economy_stalled.slice(0, 120)}
        </div>
      )}

      {!mode && (
        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center pointer-events-none gap-3">
          <div className="w-10 h-10 border-2 border-cyan-400/30 border-t-cyan-400 rounded-full animate-spin" />
          <span className="text-xs font-mono text-white/50 uppercase tracking-widest">{t('connecting')}</span>
        </div>
      )}

      {mode && !state && (
        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center pointer-events-none gap-3 px-6 text-center">
          <div
            className="w-10 h-10 rounded-full border-2 border-t-transparent animate-spin"
            style={{ borderColor: `${themeColor}55`, borderTopColor: themeColor }}
          />
          <span className="text-sm font-mono opacity-70">{t('app.connecting')}</span>
          {connectionError === 'auth' && (
            <form
              className="pointer-events-auto flex w-full max-w-sm flex-col gap-2 rounded-sm border border-amber-400/30 bg-black/70 p-4"
              onSubmit={handleMonitorLogin}
            >
              <span className="text-xs font-mono text-amber-200/90 leading-relaxed">
                {t('app.connectFailedAuth')}
              </span>
              <input
                type="password"
                autoComplete="current-password"
                value={authToken}
                onChange={(event) => setAuthToken(event.target.value)}
                placeholder={t('app.authTokenPlaceholder')}
                className="rounded-sm border border-white/20 bg-black/80 px-3 py-2 text-sm text-white outline-hidden focus:border-cyan-400/70"
              />
              <button
                type="submit"
                disabled={authBusy || !authToken.trim()}
                className="rounded-sm border border-cyan-400/50 px-3 py-2 text-xs font-mono uppercase text-cyan-200 disabled:opacity-40"
              >
                {authBusy ? t('app.authConnecting') : t('app.authSubmit')}
              </button>
              {authFailed && <span className="text-xs text-red-300">{t('app.authFailed')}</span>}
            </form>
          )}
          {connectionError === 'network' && (
            <span className="text-xs font-mono text-amber-200/90 max-w-md leading-relaxed">
              {t('app.connectFailedNetwork')}
            </span>
          )}
        </div>
      )}

      {/* Main 3D graph — always visible; remount on mode/tick avoids stale WebGL after TEST/LIVE/UNI switch */}
      <div className="absolute inset-0">
        {!show2dGraph && (
          <EcosystemGraph
            key={graphKey}
            state={mapState}
            onNodeClick={handleNodeClick}
            focusNodeId={selectedNode?.id ?? null}
            resetViewRequest={resetViewRequest}
            themeColor={themeColor}
            pulseIntensity={pulseIntensity}
            fundingEvents={state?.funding_events ?? null}
            scenario={state?.scenario ?? null}
            chart={windowedMap.chart}
            onPickUnloaded={windowedMap.onPickUnloaded}
            onCameraMove={windowedMap.onCameraMove}
          />
        )}
        {show2dGraph && (
          <EcosystemGraph2D state={graphState} onNodeClick={handleNodeClick} themeColor={themeColor} />
        )}
      </div>

      {mode && !show2dGraph && (
        <button
          type="button"
          onClick={handleResetView}
          className="absolute right-3 bottom-[calc(8rem+env(safe-area-inset-bottom))] z-20 glass-panel flex min-h-11 items-center gap-2 rounded-lg px-3 py-2 text-xs font-mono transition-colors hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 md:right-auto md:left-1/2 md:bottom-4 md:-translate-x-1/2"
          style={{ color: themeColor, borderColor: themeColor + '44' }}
          title={t('app.resetViewHint')}
        >
          <span aria-hidden="true">⌂</span>
          {t('app.resetView')}
        </button>
      )}

      {/* Top metrics bar */}
      <MetricsPanel
        summary={state?.summary ?? null}
        scenario={state?.scenario ?? null}
        mode={paintedMode ?? 'universe'}
        themeColor={themeColor}
      />

      {/* Mobile backdrop for sheets */}
      {isMobile && mobileSheet !== 'none' && (
        <button
          type="button"
          className="md:hidden fixed inset-0 z-30 bg-black/55 backdrop-blur-[2px]"
          aria-label={t('mobile.closeSheet')}
          onClick={() => handleMobileSheet('none')}
        />
      )}

      {/* Control bar — desktop top-right; mobile settings sheet */}
      {mode && (
      <ControlBar
        mode={mode}
        onModeChange={handleModeChange}
        realmLinks={realmLinks}
        theme={theme}
        onThemeChange={setTheme}
        showAI={showAI}
        onToggleAI={handleToggleAI}
        showReputation={showReputation}
        onToggleReputation={handleToggleReputation}
        showTx={showTx}
        onToggleTx={handleToggleTx}
        showScanner={showScanner}
        onToggleScanner={handleToggleScanner}
        showKnocking={showKnocking}
        onToggleKnocking={handleToggleKnocking}
        knockingCount={knockingCount}
        onShowProviders={() => setShowProviders(true)}
        pulseIntensity={pulseIntensity}
        onPulseChange={setPulseIntensity}
        themeColor={themeColor}
        mobileOpen={isMobile && mobileSheet === 'controls'}
        onMobileClose={() => handleMobileSheet('none')}
      />
      )}

      {showProviders && paintedMode === 'real' && (
        <ProviderEvents onClose={() => setShowProviders(false)} themeColor={themeColor} />
      )}

      {/* Node detail panel */}
      {selectedNode && (!isMobile || mobileSheet === 'node') && (
        selectedNode.id === 'argus' || selectedNode.group === 'argus' ? (
          <ArgusRun
            node={selectedNode}
            mode={paintedMode ?? 'universe'}
            themeColor={themeColor}
            onClose={handleCloseNode}
            mobile={isMobile}
          />
        ) : selectedNode.id === 'hephaestus' ? (
          <HephaestusRuns
            node={selectedNode}
            themeColor={themeColor}
            onClose={handleCloseNode}
            mobile={isMobile}
          />
        ) : (
          <NodeDetail
            node={selectedNode}
            onClose={handleCloseNode}
            themeColor={themeColor}
            mobile={isMobile}
            onScanAddress={(address) => { setScanAddress(address); setShowScanner(true); }}
          />
        )
      )}

      {/* AI Assistant */}
      {showAI && (!isMobile || mobileSheet === 'ai') && (
        <AIAssistant
          themeColor={themeColor}
          onClose={() => {
            setShowAI(false);
            setMobileSheet((s) => (s === 'ai' ? 'none' : s));
          }}
          monitorState={state}
          selectedNodeId={selectedNode?.id ?? null}
          onFocusNode={focusNodeById}
          mobile={isMobile}
        />
      )}

      {/* Reputation graph (LUMEN EigenTrust/PageRank over the live ecosystem) */}
      {showReputation && (!isMobile || mobileSheet === 'reputation') && (
        <ReputationGraph
          themeColor={themeColor}
          onClose={() => {
            setShowReputation(false);
            setMobileSheet((s) => (s === 'reputation' ? 'none' : s));
          }}
          monitorState={state}
          mode={paintedMode ?? 'universe'}
          mobile={isMobile}
        />
      )}

      {showKnocking && (
        <KnockingPanel
          nodes={graphState?.nodes}
          live={paintedMode === 'real'}
          themeColor={themeColor}
          onClose={() => setShowKnocking(false)}
          onFocus={(node) => {
            setShowKnocking(false);
            handleNodeClick(node);
          }}
          mobile={isMobile}
        />
      )}

      {/* Transaction flow */}
      {showTx && state && (!isMobile || mobileSheet === 'tx') && (
        <TransactionFlow
          transactions={state.transactions}
          events={state.events}
          themeColor={themeColor}
          mobile={isMobile}
        />
      )}

      {/* Chain scanner — the realm's own chain, block by block (Etherscan-style) */}
      {showScanner && (
        <ChainScanner
          themeColor={themeColor}
          realm={paintedMode ?? 'universe'}
          onClose={() => { setShowScanner(false); setScanAddress(null); }}
          mobile={isMobile}
          initialAddress={scanAddress ?? undefined}
        />
      )}

      {isMobile && (
        <MobileDock
          sheet={mobileSheet}
          onSheetChange={handleMobileSheet}
          hasNode={!!selectedNode}
          showAI={showAI}
          showReputation={showReputation}
          showTx={showTx}
          themeColor={themeColor}
        />
      )}

      {/* Holographic corner decorations — desktop only */}
      <CornerDecorations themeColor={themeColor} />

      {/* Mode indicator */}
      {mode && (
      <div className="absolute bottom-19 left-2 z-10 flex items-center gap-2 md:bottom-4 md:left-4 max-w-[55vw]">
        <div
          className="w-2 h-2 rounded-full animate-pulse"
          style={{
            backgroundColor: paintedMode === 'test' ? '#ffdd00' : paintedMode === 'universe' ? state?.scenario?.phase_color ?? '#8844ff' : '#00ff88',
            boxShadow: `0 0 8px ${paintedMode === 'test' ? '#ffdd00' : paintedMode === 'universe' ? state?.scenario?.phase_color ?? '#8844ff' : '#00ff88'}`,
          }}
        />
        <span className="text-xs font-mono opacity-60">
          {paintedMode === 'test'
            ? t('mode.footerSimulation')
            : paintedMode === 'universe'
              ? t('mode.footerUniverse', {
                  phase: t(
                    `scenario.${state?.scenario?.phase ?? 'BOOTSTRAP'}`,
                    undefined,
                    state?.scenario?.phase ?? 'BOOTSTRAP',
                  ),
                })
              : t('mode.footerLive')}
        </span>
        {state && (
          <span className="text-xs font-mono opacity-40 ml-2">
            {t('tick', { n: state.tick })}
          </span>
        )}
        <RealmSwitch links={realmLinks} />
      </div>
      )}

      {/* Honest-state badge: LIVE + crypto OFF → real blockchain disabled in settings */}
      <CryptoNotice mode={paintedMode} cryptoEnabled={cryptoEnabled} themeColor={themeColor} />
    </div>
  );
}

/** A way across to the other realm — and, in the bubble, to the bubble's own hub.
 *
 * The ecosystem runs the universe map and the live map as two separate processes behind two
 * separate paths, and until this existed you got from one to the other by knowing the URL.
 * The link lives here, on the observation deck, and deliberately NOT inside the bubble hub:
 * UNI's premise is that from the inside there is no way out, and a "back to live" link served
 * by the bubble itself would be a door in that wall.
 */
function RealmSwitch({ links }: { links: RealmLinks | null }) {
  const { t } = useI18n();
  if (!links) return null;
  const other = links.other;
  const otherLabel = other?.realm === 'live' ? t('mode.toLive') : t('mode.toUni');
  return (
    <span className="flex items-center gap-2 ml-2">
      {links.hub_url && (
        <a
          href={links.hub_url}
          target="_blank"
          rel="noreferrer"
          className="text-xs font-mono opacity-40 hover:opacity-90 underline underline-offset-2 transition-opacity"
        >
          {t('mode.uniHub')}
        </a>
      )}
      {other?.map_url && (
        <a
          href={other.map_url}
          className="text-xs font-mono opacity-40 hover:opacity-90 underline underline-offset-2 transition-opacity"
        >
          {otherLabel} →
        </a>
      )}
    </span>
  );
}

function CornerDecorations({ themeColor }: { themeColor: string }) {
  return (
    <>
      {/* Top-left corner */}
      <svg
        className="absolute top-0 left-0 w-32 h-32 pointer-events-none z-10 opacity-30 hidden md:block"
        viewBox="0 0 100 100"
      >
        <line x1="0" y1="2" x2="60" y2="2" stroke={themeColor} strokeWidth="1" />
        <line x1="2" y1="0" x2="2" y2="60" stroke={themeColor} strokeWidth="1" />
        <circle cx="8" cy="8" r="3" fill="none" stroke={themeColor} strokeWidth="0.5" opacity="0.5" />
      </svg>
      {/* Top-right corner */}
      <svg
        className="absolute top-0 right-0 w-32 h-32 pointer-events-none z-10 opacity-30 hidden md:block"
        viewBox="0 0 100 100"
      >
        <line x1="40" y1="2" x2="100" y2="2" stroke={themeColor} strokeWidth="1" />
        <line x1="98" y1="0" x2="98" y2="60" stroke={themeColor} strokeWidth="1" />
        <circle cx="92" cy="8" r="3" fill="none" stroke={themeColor} strokeWidth="0.5" opacity="0.5" />
      </svg>
      {/* Bottom-right corner */}
      <svg
        className="absolute bottom-0 right-0 w-32 h-32 pointer-events-none z-10 opacity-30 hidden md:block"
        viewBox="0 0 100 100"
      >
        <line x1="40" y1="98" x2="100" y2="98" stroke={themeColor} strokeWidth="1" />
        <line x1="98" y1="40" x2="98" y2="100" stroke={themeColor} strokeWidth="1" />
        <circle cx="92" cy="92" r="3" fill="none" stroke={themeColor} strokeWidth="0.5" opacity="0.5" />
      </svg>
    </>
  );
}
