# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Guardian v1 — watchdog for KeepTheTunnelFlow's services.

Shadow by default: logs what it WOULD do, executes nothing.
See README.md in the parent folder for the promotion ladder.
"""

from .guardian import Guardian

__all__ = ["Guardian"]
