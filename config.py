import json
import os

_config = None

def _load():
    global _config
    path = os.path.join(os.path.dirname(__file__), "config.json")
    with open(path) as f:
        _config = json.load(f)

def _ensure():
    if _config is None:
        _load()

def get(key, *subkeys, default=None):
    _ensure()
    val = _config
    for k in (key, *subkeys):
        if isinstance(val, dict):
            val = val.get(k)
            if val is None:
                return default
        else:
            return default
    return val

# Storage paths
STORAGE_CHAIN_FILE = "local_chain.json"
STORAGE_STATE_FILE = "ledger_state.json"
STORAGE_ROUTING_TABLE_FILE = "routing_table.json"
STORAGE_IDENTITY_FILE = "node_identity.json"
STORAGE_TLS_CERT_FILE = "node_tls.pem"

# Network
K_BUCKET_SIZE = 20

# P2P
PEX_COUNT = 8
REFRESH_INTERVAL = 30.0
STALE_AFTER = 120.0
BLACKLIST_TTL_BLOCKS = 100
COMMIT_CACHE_TTL = 3600.0
MAX_CONCURRENT_CONNS = 50
RATE_LIMIT_PER_SEC = 20
LRU_CAPACITY = 100000
SEEN_HASHES_CAPACITY = 100000
SEEN_MSG_IDS_CAPACITY = 50000
MAX_ENVELOPE_BYTES = 1048576
SEND_RETRIES = 3
SEND_RECV_RETRIES = 3
RETRY_BACKOFF_SECONDS = 0.5

# Timeouts
STREAM_READ_TIMEOUT = 10.0
SEND_CONNECT_TIMEOUT = 2.0
SEND_DRAIN_TIMEOUT = 2.0
SEND_AND_RECV_TIMEOUT = 5.0
SEND_RECV_CONNECT_TIMEOUT = 3.0
SEND_RECV_DRAIN_TIMEOUT = 3.0
CLIENT_READ_TIMEOUT = 20.0
CLIENT_CONNECT_TIMEOUT = 5.0
CLIENT_DRAIN_TIMEOUT = 5.0
CLIENT_RESULT_WAIT_TIMEOUT = 25.0
STATUS_READ_TIMEOUT = 10.0
STATUS_CONNECT_TIMEOUT = 5.0
STATUS_DRAIN_TIMEOUT = 5.0
STATUS_RESPONSE_WAIT_TIMEOUT = 10.0
INFERENCE_STALE_SECONDS = 30

# Intervals
MINING_LOOP_INTERVAL = 5.0
INFERENCE_LOOP_INTERVAL = 2.0

# Consensus
BLOCK_REWARD = 10.0
GENESIS_SUPPLY = 1000000.0
MAX_REORG_DEPTH = 100
MAX_BLOCK_TXS = 1000
RHO_TOLERANCE = 0.01
GENESIS_TARGET_RHO = 0.46

# Mining
TARGET_RHO = 0.46
MAX_NONCE = 100000

# Thresholds
FIREWALL_THRESHOLD = 0.85
FIREWALL_FALLBACK = 5.6
NOVELTY_PANIC = 1.2

# Fraud
RESIDUAL_TOLERANCE = 0.0
SLASH_PERCENT = 0.1
COSINE_SIMILARITY_THRESHOLD = 0.5
SLASH_CORROBORATION_K = 3
CORROBORATION_WINDOW = 3600.0

# Inference
QUORUM = 2
SIMILARITY_THRESHOLD = 0.5

# Mempool
MEMPOOL_MAX_SIZE = 5000

# Validators — permissioned consensus
VALIDATORS_ENABLED = False
VALIDATORS: set[str] = set()

# Relay — gravity tax relay incentives
RELAY_MIN_STAKE = 10.0
RELAY_POOL_FRACTION = 0.1
RELAY_DECAY = 0.99
RELAY_HEARTBEAT_INTERVAL = 60.0
RELAY_HEARTBEAT_TIMEOUT = 300.0

# Embedding
EMBEDDING_MODE = "semantic"
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

# Ingestion — web content pipeline
INGESTION_STORE_PATH = "ingested.jsonl"
INGESTION_CRAWLER_TIMEOUT = 15.0
INGESTION_CRAWLER_MAX_CONCURRENCY = 5
INGESTION_MAX_TEXT_LENGTH = 50000
INGESTION_BATCH_CRAWL_MAX_PAGES = 50
INGESTION_BATCH_CRAWL_MAX_DEPTH = 2

def _reload_from_file():
    """Overwrite all module-level globals from config.json."""
    global STORAGE_CHAIN_FILE, STORAGE_STATE_FILE, STORAGE_ROUTING_TABLE_FILE
    global STORAGE_IDENTITY_FILE, STORAGE_TLS_CERT_FILE
    global K_BUCKET_SIZE
    global PEX_COUNT, REFRESH_INTERVAL, STALE_AFTER, BLACKLIST_TTL_BLOCKS
    global COMMIT_CACHE_TTL, MAX_CONCURRENT_CONNS, RATE_LIMIT_PER_SEC
    global LRU_CAPACITY
    global SEEN_HASHES_CAPACITY, SEEN_MSG_IDS_CAPACITY, MAX_ENVELOPE_BYTES
    global SEND_RETRIES, SEND_RECV_RETRIES, RETRY_BACKOFF_SECONDS
    global STREAM_READ_TIMEOUT, SEND_CONNECT_TIMEOUT, SEND_DRAIN_TIMEOUT
    global SEND_AND_RECV_TIMEOUT, SEND_RECV_CONNECT_TIMEOUT, SEND_RECV_DRAIN_TIMEOUT
    global CLIENT_READ_TIMEOUT, CLIENT_CONNECT_TIMEOUT, CLIENT_DRAIN_TIMEOUT
    global CLIENT_RESULT_WAIT_TIMEOUT, STATUS_READ_TIMEOUT, STATUS_CONNECT_TIMEOUT
    global STATUS_DRAIN_TIMEOUT, STATUS_RESPONSE_WAIT_TIMEOUT, INFERENCE_STALE_SECONDS
    global MINING_LOOP_INTERVAL, INFERENCE_LOOP_INTERVAL
    global BLOCK_REWARD, GENESIS_SUPPLY, MAX_REORG_DEPTH, MAX_BLOCK_TXS
    global RHO_TOLERANCE, GENESIS_TARGET_RHO, TARGET_RHO, MAX_NONCE
    global FIREWALL_THRESHOLD, FIREWALL_FALLBACK, NOVELTY_PANIC
    global RESIDUAL_TOLERANCE, SLASH_PERCENT, COSINE_SIMILARITY_THRESHOLD
    global SLASH_CORROBORATION_K, CORROBORATION_WINDOW
    global QUORUM, SIMILARITY_THRESHOLD, MEMPOOL_MAX_SIZE
    global VALIDATORS_ENABLED, VALIDATORS
    global EMBEDDING_MODE, EMBEDDING_MODEL_NAME
    global RELAY_MIN_STAKE, RELAY_POOL_FRACTION, RELAY_DECAY, RELAY_HEARTBEAT_INTERVAL, RELAY_HEARTBEAT_TIMEOUT
    global INGESTION_STORE_PATH, INGESTION_CRAWLER_TIMEOUT, INGESTION_CRAWLER_MAX_CONCURRENCY, INGESTION_MAX_TEXT_LENGTH
    global INGESTION_BATCH_CRAWL_MAX_PAGES, INGESTION_BATCH_CRAWL_MAX_DEPTH
    _ensure()
    d = _config

    def g(*keys, default=None):
        val = d
        for k in keys:
            if isinstance(val, dict):
                val = val.get(k)
                if val is None:
                    return default
            else:
                return default
        return val

    # Storage
    STORAGE_CHAIN_FILE = g("storage", "chain_file", default=STORAGE_CHAIN_FILE)
    STORAGE_STATE_FILE = g("storage", "state_file", default=STORAGE_STATE_FILE)
    STORAGE_ROUTING_TABLE_FILE = g("storage", "routing_table_file", default=STORAGE_ROUTING_TABLE_FILE)
    STORAGE_IDENTITY_FILE = g("storage", "identity_file", default=STORAGE_IDENTITY_FILE)
    STORAGE_TLS_CERT_FILE = g("storage", "tls_cert_file", default=STORAGE_TLS_CERT_FILE)

    # Network
    K_BUCKET_SIZE = g("network", "k_bucket_size", default=K_BUCKET_SIZE)

    # P2P
    PEX_COUNT = g("p2p", "pex_count", default=PEX_COUNT)
    REFRESH_INTERVAL = g("p2p", "refresh_interval_seconds", default=REFRESH_INTERVAL)
    STALE_AFTER = g("p2p", "stale_after_seconds", default=STALE_AFTER)
    BLACKLIST_TTL_BLOCKS = g("p2p", "blacklist_ttl_blocks", default=BLACKLIST_TTL_BLOCKS)
    COMMIT_CACHE_TTL = g("p2p", "commit_cache_ttl_seconds", default=COMMIT_CACHE_TTL)
    MAX_CONCURRENT_CONNS = g("p2p", "max_concurrent_connections", default=MAX_CONCURRENT_CONNS)
    RATE_LIMIT_PER_SEC = g("p2p", "rate_limit_per_second", default=RATE_LIMIT_PER_SEC)
    LRU_CAPACITY = g("p2p", "lru_capacity", default=LRU_CAPACITY)
    SEEN_HASHES_CAPACITY = g("p2p", "seen_hashes_capacity", default=SEEN_HASHES_CAPACITY)
    SEEN_MSG_IDS_CAPACITY = g("p2p", "seen_msg_ids_capacity", default=SEEN_MSG_IDS_CAPACITY)
    MAX_ENVELOPE_BYTES = g("p2p", "max_envelope_bytes", default=MAX_ENVELOPE_BYTES)
    SEND_RETRIES = g("p2p", "send_retries", default=SEND_RETRIES)
    SEND_RECV_RETRIES = g("p2p", "send_recv_retries", default=SEND_RECV_RETRIES)
    RETRY_BACKOFF_SECONDS = g("p2p", "retry_backoff_seconds", default=RETRY_BACKOFF_SECONDS)

    # Timeouts
    STREAM_READ_TIMEOUT = g("timeouts", "stream_read_seconds", default=STREAM_READ_TIMEOUT)
    SEND_CONNECT_TIMEOUT = g("timeouts", "send_connect_seconds", default=SEND_CONNECT_TIMEOUT)
    SEND_DRAIN_TIMEOUT = g("timeouts", "send_drain_seconds", default=SEND_DRAIN_TIMEOUT)
    SEND_AND_RECV_TIMEOUT = g("timeouts", "send_and_recv_seconds", default=SEND_AND_RECV_TIMEOUT)
    SEND_RECV_CONNECT_TIMEOUT = g("timeouts", "send_recv_connect_seconds", default=SEND_RECV_CONNECT_TIMEOUT)
    SEND_RECV_DRAIN_TIMEOUT = g("timeouts", "send_recv_drain_seconds", default=SEND_RECV_DRAIN_TIMEOUT)
    CLIENT_READ_TIMEOUT = g("timeouts", "client_read_seconds", default=CLIENT_READ_TIMEOUT)
    CLIENT_CONNECT_TIMEOUT = g("timeouts", "client_connect_seconds", default=CLIENT_CONNECT_TIMEOUT)
    CLIENT_DRAIN_TIMEOUT = g("timeouts", "client_drain_seconds", default=CLIENT_DRAIN_TIMEOUT)
    CLIENT_RESULT_WAIT_TIMEOUT = g("timeouts", "client_result_wait_seconds", default=CLIENT_RESULT_WAIT_TIMEOUT)
    STATUS_READ_TIMEOUT = g("timeouts", "status_read_seconds", default=STATUS_READ_TIMEOUT)
    STATUS_CONNECT_TIMEOUT = g("timeouts", "status_connect_seconds", default=STATUS_CONNECT_TIMEOUT)
    STATUS_DRAIN_TIMEOUT = g("timeouts", "status_drain_seconds", default=STATUS_DRAIN_TIMEOUT)
    STATUS_RESPONSE_WAIT_TIMEOUT = g("timeouts", "status_response_wait_seconds", default=STATUS_RESPONSE_WAIT_TIMEOUT)
    INFERENCE_STALE_SECONDS = g("timeouts", "inference_stale_seconds", default=INFERENCE_STALE_SECONDS)

    # Intervals
    MINING_LOOP_INTERVAL = g("intervals", "mining_loop_seconds", default=MINING_LOOP_INTERVAL)
    INFERENCE_LOOP_INTERVAL = g("intervals", "inference_loop_seconds", default=INFERENCE_LOOP_INTERVAL)

    # Consensus
    BLOCK_REWARD = g("consensus", "block_reward", default=BLOCK_REWARD)
    GENESIS_SUPPLY = g("consensus", "genesis_supply", default=GENESIS_SUPPLY)
    MAX_REORG_DEPTH = g("consensus", "max_reorg_depth", default=MAX_REORG_DEPTH)
    MAX_BLOCK_TXS = g("consensus", "max_block_txs", default=MAX_BLOCK_TXS)
    RHO_TOLERANCE = g("consensus", "rho_tolerance", default=RHO_TOLERANCE)
    GENESIS_TARGET_RHO = g("consensus", "genesis_target_rho", default=GENESIS_TARGET_RHO)

    # Mining
    TARGET_RHO = g("mining", "target_rho", default=TARGET_RHO)
    MAX_NONCE = g("mining", "max_nonce", default=MAX_NONCE)

    # Thresholds
    FIREWALL_THRESHOLD = g("thresholds", "firewall", default=FIREWALL_THRESHOLD)
    FIREWALL_FALLBACK = g("thresholds", "firewall_fallback", default=FIREWALL_FALLBACK)
    NOVELTY_PANIC = g("thresholds", "novelty_panic", default=NOVELTY_PANIC)

    # Fraud
    RESIDUAL_TOLERANCE = g("fraud", "residual_tolerance", default=RESIDUAL_TOLERANCE)
    SLASH_PERCENT = g("fraud", "slash_percent", default=SLASH_PERCENT)
    COSINE_SIMILARITY_THRESHOLD = g("fraud", "distance_threshold", default=COSINE_SIMILARITY_THRESHOLD)
    SLASH_CORROBORATION_K = g("fraud", "slash_corroboration_k", default=SLASH_CORROBORATION_K)
    CORROBORATION_WINDOW = g("fraud", "corroboration_window_seconds", default=CORROBORATION_WINDOW)

    # Inference
    QUORUM = g("inference", "quorum", default=QUORUM)
    SIMILARITY_THRESHOLD = g("inference", "distance_threshold", default=SIMILARITY_THRESHOLD)

    # Mempool
    MEMPOOL_MAX_SIZE = g("mempool", "max_size", default=MEMPOOL_MAX_SIZE)

    # Validators
    vd = d.get("validators", {})
    VALIDATORS_ENABLED = vd.get("enabled", False) if isinstance(vd, dict) else False
    raw = vd.get("pubkeys", []) if isinstance(vd, dict) else []
    VALIDATORS = set(raw) if isinstance(raw, list) else set()

    # Relay
    rd = d.get("relay", {})
    RELAY_MIN_STAKE = rd.get("min_stake", RELAY_MIN_STAKE) if isinstance(rd, dict) else RELAY_MIN_STAKE
    RELAY_POOL_FRACTION = rd.get("pool_fraction", RELAY_POOL_FRACTION) if isinstance(rd, dict) else RELAY_POOL_FRACTION
    RELAY_DECAY = rd.get("decay", RELAY_DECAY) if isinstance(rd, dict) else RELAY_DECAY
    RELAY_HEARTBEAT_INTERVAL = rd.get("heartbeat_interval_seconds", RELAY_HEARTBEAT_INTERVAL) if isinstance(rd, dict) else RELAY_HEARTBEAT_INTERVAL
    RELAY_HEARTBEAT_TIMEOUT = rd.get("heartbeat_timeout_seconds", RELAY_HEARTBEAT_TIMEOUT) if isinstance(rd, dict) else RELAY_HEARTBEAT_TIMEOUT

    # Embedding
    ed = d.get("embedding", {})
    EMBEDDING_MODE = ed.get("mode", EMBEDDING_MODE) if isinstance(ed, dict) else EMBEDDING_MODE
    EMBEDDING_MODEL_NAME = ed.get("model_name", EMBEDDING_MODEL_NAME) if isinstance(ed, dict) else EMBEDDING_MODEL_NAME

    # Ingestion
    ind = d.get("ingestion", {})
    INGESTION_STORE_PATH = ind.get("store_path", INGESTION_STORE_PATH) if isinstance(ind, dict) else INGESTION_STORE_PATH
    INGESTION_CRAWLER_TIMEOUT = ind.get("crawler_timeout", INGESTION_CRAWLER_TIMEOUT) if isinstance(ind, dict) else INGESTION_CRAWLER_TIMEOUT
    INGESTION_CRAWLER_MAX_CONCURRENCY = ind.get("crawler_max_concurrency", INGESTION_CRAWLER_MAX_CONCURRENCY) if isinstance(ind, dict) else INGESTION_CRAWLER_MAX_CONCURRENCY
    INGESTION_BATCH_CRAWL_MAX_PAGES = ind.get("batch_crawl_max_pages", INGESTION_BATCH_CRAWL_MAX_PAGES) if isinstance(ind, dict) else INGESTION_BATCH_CRAWL_MAX_PAGES
    INGESTION_BATCH_CRAWL_MAX_DEPTH = ind.get("batch_crawl_max_depth", INGESTION_BATCH_CRAWL_MAX_DEPTH) if isinstance(ind, dict) else INGESTION_BATCH_CRAWL_MAX_DEPTH
    INGESTION_MAX_TEXT_LENGTH = ind.get("max_text_length", INGESTION_MAX_TEXT_LENGTH) if isinstance(ind, dict) else INGESTION_MAX_TEXT_LENGTH

# Auto-load on import
_reload_from_file()
