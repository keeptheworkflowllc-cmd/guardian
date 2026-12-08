# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Guardian v1.2 CLI — run standalone for testing, or import Guardian from
KeepTheTunnelFlow's server.py and start it as a daemon thread:

    from guardian import Guardian
    import threading
    g = Guardian(base_dir=HERE)  # HERE = folder with server.py
    threading.Thread(target=g.run, daemon=True).start()

Usage:
  python -m guardian --mode shadow       # default: log only, act never
  python -m guardian --mode live-tier0   # Tier 0 recoveries enabled
  python -m guardian --mode off          # kill switch
  python -m guardian --dry-run           # alias for --mode shadow
  python -m guardian --mode shadow --once --interval 5
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from guardian import Guardian  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="Guardian v1.2 watchdog")
    parser.add_argument("--mode", default=None,
                        choices=["shadow", "live-tier0", "off", "dry-run"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=None)
    parser.add_argument("--base-dir", default=None)
    args = parser.parse_args(argv)
    mode = "shadow" if args.dry_run else args.mode
    guardian = Guardian(base_dir=args.base_dir, mode=mode)
    if args.interval is not None:
        guardian.interval = float(args.interval)
    if args.once:
        guardian.tick()
        return 0
    return guardian.run()


if __name__ == "__main__":
    sys.exit(main())
