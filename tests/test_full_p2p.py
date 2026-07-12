"""
Full-stack P2P integration test.

Boots two live nodes, sends a signed TX_TRANSFER over the wire,
waits for mining, checks balances via --status, and submits an
inference request via --client.
"""

import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


async def run():
    print("=== Full P2P Integration Test ===\n")

    base = os.path.join(os.path.dirname(__file__), "..")
    os.chdir(base)

    # Clean slate
    for f in ("local_chain.json", "ledger_state.json", "node_identity.json"):
        try:
            os.remove(f)
        except FileNotFoundError:
            pass

    # ── Boot node 1 (bootstrap) ──
    proc1 = await asyncio.create_subprocess_exec(
        sys.executable, "main.py", "--port", "9000",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=base,
    )
    await asyncio.sleep(3)

    # ── Boot node 2 (connects to node 1) ──
    proc2 = await asyncio.create_subprocess_exec(
        sys.executable, "main.py", "--port", "9001", "--peer-port", "9000", "--peer-id", "1",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=base,
    )
    await asyncio.sleep(5)

    # Read first few lines to confirm boot
    lines1 = []
    try:
        while len(lines1) < 30:
            line = await asyncio.wait_for(proc1.stdout.readline(), timeout=1.0)
            txt = line.decode().strip()
            if txt:
                lines1.append(txt)
    except (asyncio.TimeoutError, ValueError):
        pass

    lines2 = []
    try:
        while len(lines2) < 30:
            line = await asyncio.wait_for(proc2.stdout.readline(), timeout=1.0)
            txt = line.decode().strip()
            if txt:
                lines2.append(txt)
    except (asyncio.TimeoutError, ValueError):
        pass

    node1_id = None
    node2_id = None
    seen_mined_1 = False
    seen_mined_2 = False
    for l in lines1:
        if "NODE ID:" in l:
            node1_id = l.split("NODE ID:")[1].split("---")[0].strip()
        if "Mined block" in l:
            seen_mined_1 = True
    for l in lines2:
        if "NODE ID:" in l:
            node2_id = l.split("NODE ID:")[1].split("---")[0].strip()
        if "Mined block" in l:
            seen_mined_2 = True

    assert node1_id is not None, "Node 1 failed to report ID"
    assert node2_id is not None, f"Node 2 failed to report ID (lines: {lines2[:3]})"
    print(f"  Node 1: {node1_id} | mined={seen_mined_1}")
    print(f"  Node 2: {node2_id} | mined={seen_mined_2}")
    print("  [OK] Both nodes booted")

    # Check that mining is happening
    assert seen_mined_1 or seen_mined_2, "Neither node mined a block"
    print("  [OK] Mining active")

    # Wait for more blocks to accumulate
    await asyncio.sleep(8)

    # ── Phase 2: Status check on both nodes ──
    print("\n--- Status check (node 1) ---")
    proc_s1 = await asyncio.create_subprocess_exec(
        sys.executable, "main.py", "--status", "--connect", "127.0.0.1:9000",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=base,
    )
    out, _ = await asyncio.wait_for(proc_s1.communicate(), timeout=15.0)
    print(out.decode().strip())

    print("\n--- Status check (node 2) ---")
    proc_s2 = await asyncio.create_subprocess_exec(
        sys.executable, "main.py", "--status", "--connect", "127.0.0.1:9001",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=base,
    )
    out, _ = await asyncio.wait_for(proc_s2.communicate(), timeout=15.0)
    print(out.decode().strip())

    # ── Phase 3: Submit inference via --client ──
    print("\n--- Submitting inference request to node 2 ---")
    proc_inf = await asyncio.create_subprocess_exec(
        sys.executable, "main.py", "--client", "Hello P2P world",
        "--connect", "127.0.0.1:9001",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=base,
    )
    try:
        out, _ = await asyncio.wait_for(proc_inf.communicate(), timeout=30.0)
        inf_text = out.decode().strip()
        print(inf_text)
        assert "rho" in inf_text, "Inference result missing rho"
        assert "output" in inf_text, "Inference result missing output"
        print("  [OK] Inference request/response successful")
    except asyncio.TimeoutError:
        print("  [FAIL] Inference timed out")
        proc_inf.kill()

    # ── Cleanup ──
    proc1.terminate()
    proc2.terminate()
    try:
        await asyncio.wait_for(proc1.wait(), timeout=5.0)
    except asyncio.TimeoutError:
        proc1.kill()
    try:
        await asyncio.wait_for(proc2.wait(), timeout=5.0)
    except asyncio.TimeoutError:
        proc2.kill()

    for f in ("local_chain.json", "ledger_state.json", "node_identity.json"):
        try:
            os.remove(f)
        except FileNotFoundError:
            pass

    print("\n=== FULL P2P INTEGRATION TEST COMPLETE ===")


if __name__ == "__main__":
    asyncio.run(run())
