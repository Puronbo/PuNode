import sys, os
sys.path.insert(0, os.getcwd())
import time
from core.crease_embed import CreaseEmbed

embedder = CreaseEmbed()

def estimate_difficulty(target_rho: float, samples: int = 50, max_nonce: int = 50000) -> dict:
    successes = 0
    attempts = []
    for _ in range(samples):
        content = "benchmark-" + str(time.time_ns())
        for nonce in range(1, max_nonce + 1):
            r = embedder.rho(content + str(nonce))
            if r >= target_rho:
                attempts.append(nonce)
                successes += 1
                break
    pct = successes / samples * 100
    avg_n = sum(attempts) / len(attempts) if attempts else None
    return {
        "target_rho": target_rho,
        "success_pct": round(pct, 1),
        "avg_nonce": round(avg_n, 0) if avg_n else None,
        "median_nonce": round(sorted(attempts)[len(attempts)//2], 0) if attempts else None,
    }

results = []
# Use adaptive max_nonce per level
configs = [
    (0.40, 2000, 200),
    (0.42, 5000, 200),
    (0.44, 10000, 200),
    (0.46, 50000, 200),
    (0.48, 50000, 100),
    (0.50, 50000, 50),
    (0.52, 50000, 30),
]
for target, max_nc, samples in configs:
    r = estimate_difficulty(target, samples=samples, max_nonce=max_nc)
    results.append(r)
    ns = f"avg {r['avg_nonce']:.0f}" if r["avg_nonce"] else "---"
    md = f"med {r['median_nonce']:.0f}" if r["median_nonce"] else "---"
    print(f"  rho >= {r['target_rho']:.2f}: {r['success_pct']}%  {ns}  {md}")
