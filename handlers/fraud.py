import hashlib
import json
import logging
import time

import config
from config import (
    RESIDUAL_TOLERANCE, SLASH_PERCENT,
    CORROBORATION_WINDOW, SLASH_CORROBORATION_K, FIREWALL_FALLBACK,
    BLACKLIST_TTL_BLOCKS, COSINE_SIMILARITY_THRESHOLD,
)
from p2p.protocol import MessageEnvelope, MessageType
from core.hyperbolic import distance as hyper_distance

logger = logging.getLogger("FraudHandler")


def _proof_hash(env: MessageEnvelope) -> str:
    payload = env.payload or {}
    accused_env_raw = payload.get("accused_envelope", "")
    request_id = payload.get("request_id", "")
    # Hash over the proof's inner content AND the accuser's pubkey. This
    # way the same proof relayed by the same accuser through N peers
    # dedupes to one; BUT different accusers independently flagging the
    # same accused output for the same request each get their own entry,
    # so they properly accumulate toward K.
    raw = json.dumps({
        "request_id": request_id,
        "accused_envelope": accused_env_raw,
        "accuser_pubkey": env.pubkey,
    }, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


async def handle_fraud_proof(node, engine, env: MessageEnvelope, state=None):
    payload = env.payload
    if not payload:
        return

    # ── Proof-level dedup: same proof relayed by different peers ──
    ph = _proof_hash(env)
    seen_key = f"fraud:{ph}"
    if hasattr(node, "seen_msg_ids") and seen_key in node.seen_msg_ids:
        return
    if hasattr(node, "seen_msg_ids"):
        node.seen_msg_ids.add(seen_key)

    if not env.verify():
        logger.warning("FRAUD_PROOF outer envelope signature invalid - dropping")
        return

    # Gossip: relay this verified proof to all peers so they can independently
    # verify it too. Each receiving node re-runs the full verification
    # pipeline — gossip adds reach, not credibility.
    if hasattr(node, "broadcast"):
        await node.broadcast(env)

    accused_envelope_raw = payload.get("accused_envelope")
    if not accused_envelope_raw:
        return

    try:
        if isinstance(accused_envelope_raw, str):
            accused_env = MessageEnvelope.decode(accused_envelope_raw.encode())
        else:
            accused_env = MessageEnvelope.decode(accused_envelope_raw)
    except Exception:
        logger.warning("FRAUD_PROOF: could not decode embedded envelope")
        return

    if not accused_env.verify():
        logger.warning("FRAUD_PROOF: embedded envelope signature invalid")
        return

    from p2p.crypto import make_node_id
    accused_id = make_node_id(bytes.fromhex(accused_env.pubkey))

    if accused_id == node.node_id:
        logger.warning("FRAUD_PROOF: self-accusation skipped")
        return

    accused_payload = accused_env.payload or {}
    output = accused_payload.get("output")
    if not output:
        logger.warning("FRAUD_PROOF: no output vector in accused envelope")
        return

    residual = await engine.calculate_novelty(output)
    threshold = env.payload.get("firewall_threshold", FIREWALL_FALLBACK)

    if residual <= threshold:
        logger.info(f"FRAUD_PROOF rejected: residual {residual:.4f} ≤ threshold")
        return

    # ── Check if accused output is consistent with consensus vector
    #    from the original INFERENCE_COMMIT for this request.
    #    If hyperbolic distance is small, the PCA false positive is overridden. ──
    request_id = payload.get("request_id", "")
    consensus_override = False
    if request_id and accused_payload.get("request_id") == request_id:
        if hasattr(node, "prune_commit_cache"):
            node.prune_commit_cache()
        cache = getattr(node, "commit_cache", {})
        cached = cache.get(request_id)
        if cached is not None:
            cached_vector, _cached_hash, _ts = cached
            hd = hyper_distance(output, cached_vector)
            if hd < COSINE_SIMILARITY_THRESHOLD:
                logger.info(
                    f"FRAUD_PROOF overridden: hyperbolic distance {hd:.4f} < threshold "
                    f"(PCA residual {residual:.4f} was a false positive)"
                )
                consensus_override = True

    if not consensus_override:
        node.blacklist[accused_id] = node.height + BLACKLIST_TTL_BLOCKS

        # ── K-of-N: always blacklist (M=1), slash only with K distinct accusers ──
        slash_amount = 0.0
        if state is not None:
            from p2p.crypto import make_node_id
            accuser_id = make_node_id(bytes.fromhex(env.pubkey))

            if hasattr(node, "corroborations"):
                if accused_id not in node.corroborations:
                    node.corroborations[accused_id] = {}
                node.corroborations[accused_id][accuser_id] = time.time()
                if hasattr(node, "prune_corroborations"):
                    node.prune_corroborations()
                accuser_count = len(node.corroborations.get(accused_id, {}))
            else:
                accuser_count = 1  # fallback

            if accuser_count >= SLASH_CORROBORATION_K:
                acc = state.get(accused_id)
                if acc is not None:
                    slash_amount = acc.stake * SLASH_PERCENT
                    try:
                        state.apply_delta(accused_id, stake_delta=-slash_amount)
                        logger.warning(
                            f"Slashing {accused_id}: {slash_amount:.2f} stake removed "
                            f"(corroborations: {accuser_count})"
                        )
                    except ValueError:
                        state.apply_delta(accused_id, stake_delta=-acc.stake)
                        slash_amount = acc.stake
                        logger.warning(
                            f"Slashing {accused_id}: {slash_amount:.2f} (full stake, "
                            f"corroborations: {accuser_count})"
                        )
            else:
                logger.info(
                    f"Blacklisted {accused_id} but no slash "
                    f"(corroborations: {accuser_count}/{SLASH_CORROBORATION_K})"
                )

        logger.warning(
            f"Blacklisted node {accused_id} "
            f"[residual {residual:.4f} > threshold {threshold:.4f}] "
            f"slashed {slash_amount:.2f}"
        )
    else:
        logger.info(
            f"FRAUD_PROOF: PCA residual {residual:.4f} > threshold but "
            f"consensus override applied - no action taken"
        )
