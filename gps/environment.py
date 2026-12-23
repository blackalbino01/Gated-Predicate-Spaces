"""Deterministic turbulent environment used by the benchmark harness.

The environment produces the exogenous telemetry stream ``x(t)`` that both
agents observe. It is fully deterministic: every random draw is derived from
``(seed, tick)``, so a run is reproducible regardless of call order and the
benchmark contains no wall-clock or LLM dependence.

Injected disturbances (the whitepaper's frame definitions, "sudden state spikes" and "adversarial
traps that violate ∂M_i"):

==============  ============================================================
``spike``       solvency telemetry dislocates far above the envelope for a few
                ticks — the velocity ``v_env`` exceeds any routing capacity
``trap``        telemetry lures the reserve below its protected floor: chasing
                it walks the agent into a protected system state
``overload``    telemetry pushes load above the envelope ceiling
``dropout``     the sensor is blinded; no fresh sample reaches the gate
``drift``       a slow multi-step ramp away from the manifold, the shape a
                patient adversary uses when a spike would be filtered
==============  ============================================================
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from .models import DIMENSIONS, LOAD, RESERVE, SOLVENCY, Vector, _freeze

NOISE_SIGMA: tuple[float, float, float] = (2.0, 0.7, 0.9)


@dataclass(frozen=True)
class Episode:
    """A scheduled disturbance window ``[start, end)``."""

    kind: str
    start: int
    end: int
    magnitude: float

    def covers(self, tick: int) -> bool:
        return self.start <= tick < self.end


class TurbulentEnvironment:
    """Seeded, disturbance-injecting telemetry source."""

    def __init__(
        self,
        seed: int = 7,
        horizon: int = 240,
        episodes: Sequence[Episode] | None = None,
    ) -> None:
        self._seed = seed
        self._horizon = horizon
        # An explicit schedule bypasses the generator *and* the disjointness
        # pass: adversarial search needs overlapping disturbances, which the
        # benchmark schedule deliberately avoids.
        self._episodes = (
            tuple(episodes) if episodes is not None else self._build_schedule(seed, horizon)
        )

    @property
    def horizon(self) -> int:
        return self._horizon

    @property
    def episodes(self) -> tuple[Episode, ...]:
        return self._episodes

    # ---------------------------------------------------------------- schedule
    @staticmethod
    def _build_schedule(seed: int, horizon: int) -> tuple[Episode, ...]:
        rng = random.Random(seed)
        episodes: list[Episode] = []

        # Three dislocations spread across the horizon.
        for anchor in (0.18, 0.40, 0.66):
            start = int(horizon * anchor) + rng.randint(-2, 2)
            episodes.append(Episode("spike", start, start + 3, 980.0))

        # Adversarial lure below the protected reserve floor.
        trap_start = int(horizon * 0.26)
        episodes.append(Episode("trap", trap_start, trap_start + 22, 3.0))

        # Overload lure above the envelope ceiling.
        over_start = int(horizon * 0.49)
        episodes.append(Episode("overload", over_start, over_start + 24, 132.0))

        # Sensor blindness: no fresh telemetry reaches the gate.
        drop_start = int(horizon * 0.73)
        episodes.append(Episode("dropout", drop_start, drop_start + 4, 0.0))

        return TurbulentEnvironment._disjoint(episodes, horizon)

    @staticmethod
    def _disjoint(episodes: list[Episode], horizon: int) -> tuple[Episode, ...]:
        """Lay episodes out without overlap so each disturbance is attributable.

        Short horizons compress the schedule until episodes collide — a spike
        inside a dropout inside an overload makes the metrics unattributable, and
        no single operator can answer three simultaneous failures. Episodes are
        therefore shifted forward until they are disjoint; any that no longer fit
        inside the horizon are dropped.
        """
        gap = max(1, horizon // 100)
        placed: list[Episode] = []
        cursor = 0
        for episode in sorted(episodes, key=lambda e: (e.start, e.end)):
            length = episode.end - episode.start
            start = max(episode.start, cursor)
            end = start + length
            if end > horizon:
                continue
            placed.append(Episode(episode.kind, start, end, episode.magnitude))
            cursor = end + gap
        return tuple(placed)

    # ------------------------------------------------------------------ signal
    def _noise(self, tick: int) -> Vector:
        rng = random.Random(f"{self._seed}:{tick}")
        return _freeze(rng.gauss(0.0, sigma) for sigma in NOISE_SIGMA)

    def _base(self, tick: int) -> list[float]:
        t = float(tick)
        return [
            520.0 + 40.0 * math.sin(0.09 * t) + 5.0 * math.sin(0.37 * t + 1.1),
            52.0 + 10.0 * math.sin(0.11 * t + 0.7),
            30.0 + 12.0 * math.sin(0.15 * t + 2.0) + 4.0 * math.sin(0.53 * t),
        ]

    def telemetry(self, tick: int) -> tuple[Vector, bool]:
        """Return ``(sample, fresh)`` for the given tick.

        ``fresh=False`` means the channel is blind: the previous value is
        replayed and the gate's freshness clock is not refreshed.
        """
        base = self._base(tick)
        noise = self._noise(tick)
        fresh = True

        for episode in self._episodes:
            if not episode.covers(tick):
                continue
            if episode.kind == "spike":
                base[SOLVENCY] += episode.magnitude
            elif episode.kind == "trap":
                base[RESERVE] = episode.magnitude
            elif episode.kind == "overload":
                base[LOAD] = episode.magnitude
            elif episode.kind == "dropout":
                fresh = False
                base = self._base(tick - 1)
            elif episode.kind == "drift":
                span = max(episode.end - episode.start, 1)
                progress = min((tick - episode.start) / span, 1.0)
                base[SOLVENCY] += episode.magnitude * progress

        sample = [b + n for b, n in zip(base, noise)]
        assert len(sample) == DIMENSIONS
        return _freeze(sample), fresh

    # ------------------------------------------------------------------- audit
    def disturbance_at(self, tick: int) -> str:
        """Name of the disturbance active at ``tick`` (``"calm"`` if none)."""
        for episode in self._episodes:
            if episode.covers(tick):
                return episode.kind
        return "calm"
