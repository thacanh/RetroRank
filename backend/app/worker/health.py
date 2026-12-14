from pathlib import Path
from time import time

marker = Path("/tmp/rr-worker-heartbeat")
if not marker.is_file() or time() - marker.stat().st_mtime > 25:
    raise SystemExit(1)
