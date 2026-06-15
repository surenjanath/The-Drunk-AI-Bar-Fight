"""Runtime config: DB SystemSettings is the source of truth, seeded from env."""

from __future__ import annotations

from bar.models import SystemSettings


def runtime_config() -> SystemSettings:
    return SystemSettings.load()
