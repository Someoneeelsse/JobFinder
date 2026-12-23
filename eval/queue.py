"""Run several evaluation setups one after another, unattended (one at a time: they share the GPU)."""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent


def busy() -> bool:
    """A run saved an answer in the last 4 minutes (a slow, thinking answer can take that long)."""
    runs = list((HERE / "runs").glob("*.json"))
    return bool(runs) and time.time() - max(p.stat().st_mtime for p in runs) < 240


def main():
    log = (HERE / "queue.log").open("a", encoding="utf-8")
    while busy():
        time.sleep(20)
    for setup in sys.argv[1:]:
        log.write(f"\n######## {setup}\n")
        log.flush()
        subprocess.run([sys.executable, "-m", "eval.run_facts", *setup.split(), "-v"], cwd=HERE.parent,
                       stdout=log, stderr=subprocess.STDOUT, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    log.write("\n######## all done\n")
    log.close()


if __name__ == "__main__":
    main()
