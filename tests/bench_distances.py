"""Calibrate distance_threshold by measuring intra/inter-cluster distances."""

import sys, os
sys.path.insert(0, os.getcwd())
import numpy as np
from core.crease_embed import CreaseEmbed
from core.hyperbolic import distance

embedder = CreaseEmbed()
C0 = np.zeros(48, dtype=np.float32)

# "Same content" nodes should produce identical embeddings
content_a = "the quick brown fox"
embed_a1 = np.asarray(embedder.embed(content_a), dtype=np.float32)
embed_a2 = np.asarray(embedder.embed(content_a), dtype=np.float32)
d_same = float(distance(embed_a1, embed_a2))

# "Similar content" — small edit
content_b = "the quick brown fox!"
embed_b = np.asarray(embedder.embed(content_b), dtype=np.float32)
d_similar = float(distance(embed_a1, embed_b))

# Random content — this is the baseline for "unrelated"
N = 200
rand_embeds = [np.asarray(embedder.embed(f"random-{i}"), dtype=np.float32) for i in range(N)]
dists = [float(distance(rand_embeds[i], rand_embeds[j]))
         for i in range(min(N, 50)) for j in range(i+1, min(N, 50))]
dists = np.array(dists)

print(f"Same content distance:  {d_same:.6f} (should be ~0)")
print(f"Similar content dist:   {d_similar:.4f}")
print(f"Random pair distances:  mean={dists.mean():.4f}  std={dists.std():.4f}")
print(f"  min={dists.min():.4f}  P5={np.percentile(dists,5):.4f}  P10={np.percentile(dists,10):.4f}")
print(f"  P50={np.percentile(dists,50):.4f}  P90={np.percentile(dists,90):.4f}  max={dists.max():.4f}")
print()

# Intra-cluster: multiple hashes of the same semantic content (same topic at different wordings)
topic_phrases = [
    "solar energy panel installation",
    "solar power photovoltaic system",
    "rooftop solar panel setup",
    "photovoltaic energy collection",
    "solar module mounting process",
]
topic_embeds = [np.asarray(embedder.embed(p), dtype=np.float32) for p in topic_phrases]
topic_dists = [float(distance(topic_embeds[i], topic_embeds[j]))
               for i in range(len(topic_embeds)) for j in range(i+1, len(topic_embeds))]
topic_dists = np.array(topic_dists)
print(f"Within-topic distances: mean={topic_dists.mean():.4f}  std={topic_dists.std():.4f}")
print(f"  min={topic_dists.min():.4f}  max={topic_dists.max():.4f}")

# Inter-cluster: compare topic cluster to random
cross_dists = [float(distance(topic_embeds[0], r)) for r in rand_embeds[:50]]
cross_dists = np.array(cross_dists)
print(f"Cross-cluster distances: mean={cross_dists.mean():.4f}  std={cross_dists.std():.4f}")
print(f"  min={cross_dists.min():.4f}  P10={np.percentile(cross_dists,10):.4f}")
print(f"  P50={np.percentile(cross_dists,50):.4f}  max={cross_dists.max():.4f}")
print()
print("Recommended threshold: pick a value between intra-cluster max and inter-cluster min")
print(f"  intra max: {topic_dists.max():.4f}  inter min: {cross_dists.min():.4f}")
