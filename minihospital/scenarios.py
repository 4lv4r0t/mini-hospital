"""Escenarios y generacion de pacientes.

Parte del ROL B (compañero). Define la configuracion de una partida y como
llegan los pacientes a urgencias. Usa solo la libreria estandar (`random`),
asi que es reproducible fijando una semilla.

Un escenario describe:
  - el tamaño del hospital (camas, medicos) y la duracion (turnos),
  - como llegan los pacientes (cuantos por turno y de que gravedad).

Idea para ampliar: cargar escenarios desde un archivo JSON para tener
"oleadas" de pacientes y poder diseñar niveles sin tocar codigo.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .models import ESI_LEVELS, Patient


@dataclass
class ScenarioConfig:
    """Parametros de una partida."""

    name: str = "base"
    total_turns: int = 30
    total_beds: int = 5
    total_doctors: int = 2
    arrivals_per_turn: float = 1.5   # media de llegadas por turno (Poisson)
    seed: int | None = 42
    # Pesos de gravedad por nivel ESI (1 critico .. 5 leve).
    esi_weights: tuple[float, ...] = (0.1, 0.2, 0.35, 0.2, 0.15)


# Parametros clinicos por nivel ESI: cuanto se deterioran y cuanto cuesta tratarlos.
# ESI 1 es el mas grave: se deteriora rapido y necesita mas tratamiento.
_ESI_PROFILE = {
    1: {"health": (40, 60), "deterioration": (12, 18), "treatment_turns": (3, 4)},
    2: {"health": (50, 70), "deterioration": (7, 11), "treatment_turns": (2, 3)},
    3: {"health": (60, 85), "deterioration": (3, 6), "treatment_turns": (2, 2)},
    4: {"health": (75, 95), "deterioration": (1, 3), "treatment_turns": (1, 2)},
    5: {"health": (85, 100), "deterioration": (0, 1), "treatment_turns": (1, 1)},
}


class PatientGenerator:
    """Genera pacientes para un escenario de forma reproducible."""

    def __init__(self, config: ScenarioConfig):
        self.config = config
        self._rng = random.Random(config.seed)
        self._counter = 0

    def arrivals_for_turn(self, turn: int) -> list[Patient]:
        """Devuelve los pacientes que llegan en un turno dado."""
        n = self._poisson(self.config.arrivals_per_turn)
        return [self._make_patient(turn) for _ in range(n)]

    def _make_patient(self, turn: int) -> Patient:
        esi = self._rng.choices(ESI_LEVELS, weights=self.config.esi_weights, k=1)[0]
        profile = _ESI_PROFILE[esi]
        self._counter += 1
        return Patient(
            id=f"E{self._counter:03d}",
            esi=esi,
            health=float(self._rng.randint(*profile["health"])),
            deterioration=float(self._rng.randint(*profile["deterioration"])),
            treatment_turns=self._rng.randint(*profile["treatment_turns"]),
            arrival_turn=turn,
        )

    def _poisson(self, lam: float) -> int:
        """Muestreo Poisson simple (algoritmo de Knuth) sin dependencias externas."""
        import math

        limit = math.exp(-lam)
        k = 0
        p = 1.0
        while True:
            k += 1
            p *= self._rng.random()
            if p <= limit:
                return k - 1


# Escenarios predefinidos listos para jugar.
SCENARIOS: dict[str, ScenarioConfig] = {
    "base": ScenarioConfig(name="base"),
    "tranquilo": ScenarioConfig(
        name="tranquilo", arrivals_per_turn=0.8, total_beds=6, total_doctors=3
    ),
    "saturado": ScenarioConfig(
        name="saturado",
        arrivals_per_turn=3.0,
        total_beds=4,
        total_doctors=2,
        esi_weights=(0.2, 0.3, 0.3, 0.1, 0.1),
    ),
}


def get_scenario(name: str) -> ScenarioConfig:
    """Devuelve un escenario por nombre, o lanza ValueError si no existe."""
    try:
        return SCENARIOS[name]
    except KeyError:
        disponibles = ", ".join(sorted(SCENARIOS))
        raise ValueError(f"Escenario '{name}' no existe. Disponibles: {disponibles}")
