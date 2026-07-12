Phase 3 — Reputation System (completed)

All four originally scoped components have been implemented. This doc is now
historical reference; see the source files for the live design.

1. Decay / bounded blacklist  — IMPLEMENTED
   File: p2p/p2p_node.py :: BLACKLIST_TTL_BLOCKS = 100
   File: p2p/p2p_node.py :: is_blacklisted() lazy-prunes on check

2. Challenge / rebuttal via consensus override — IMPLEMENTED (without round-trip)
   The original CHALLENGE/REBUTTAL protocol was deprecated in favor of a local
   cosine-vs-consensus check at FRAUD_PROOF receipt time. Accused's signed
   output is compared against the locally cached frozen consensus vector
   (from a previously receipt-verified INFERENCE_COMMIT) and if cosine >= 0.95
   the PCA false positive is overridden — no blacklist, no slash.
   File: handlers/fraud.py :: handle_fraud_proof (consensus_override branch)
   core cache: p2p/p2p_node :: commit_cache (pruned per COMMIT_CACHE_TTL)

3. K-of-N corroboration — IMPLEMENTED
   Split gate: blacklist at M=1 (cost is reversible), slash only at M>=K.
   Accuser identity derived from env.pubkey (not sender_id), deduped in a
   dict[accused_id, dict[accuser_id, timestamp]] with a pruning TTL.
   Dedup also applies to FRAUD_PROOF gossip (see below) via proof hash:
   hash(request_id, accused_envelope, accuser_pubkey).
   File: handlers/fraud.py :: handle_fraud_proof (K-of-N branch)
   Tracker: p2p/p2p_node.py :: corroborations (CORROBORATION_WINDOW=1h)

4. Blacklist gossip — IMPLEMENTED
   FRAUD_PROOF messages are relayed (via broadcast) after verification.
   No BLACKLIST_ANNOUNCEMENT message type exists; the raw proof is forwarded.
   Each receiving node re-runs handle_fraud_proof independently.
   Dedup uses proof hash (including accuser_pubkey) so same proof relayed
   by different peers is handled once, but different accusers' proofs are
   kept separate for proper K-of-N counting.
   File: handlers/fraud.py :: handle_fraud_proof (relay at line 57-58)

Design invariant carried through all components:
  Evidence, not assertion. Every node independently verifies every proof.
  Gossip adds reach, not credibility. The system never propagates a verdict;
  it propagates signed evidence that each verifier independently judges.
