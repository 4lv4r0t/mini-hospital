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

from .adversarial import AdversarialEvent, EventType
from .conditions import CONDITIONS, ConditionProfile, get_condition
from .models import Patient


@dataclass
class ScenarioConfig:
    """Parametros de una partida."""

    name: str = "base"
    total_turns: int = 30
    total_beds: int = 5
    total_doctors: int = 2
    arrivals_per_turn: float = 1.5   # media de llegadas por turno (Poisson)
    seed: int | None = 42
    # --- Recurso diagnostico (Fase 2) ---
    # Pruebas (lab/TAC) que se pueden procesar por turno y cuanto tarda cada una.
    diagnostic_capacity: int = 2
    diagnostic_turns: int = 1
    # Mezcla de enfermedades: clave de perfil -> peso relativo de aparicion.
    # Si es None, se usa una mezcla uniforme de todos los perfiles.
    condition_weights: dict[str, float] | None = None
    # --- Eventos adversariales (Fase 4) ---
    events: list[AdversarialEvent] = field(default_factory=list)


class PatientGenerator:
    """Genera pacientes para un escenario de forma reproducible."""

    def __init__(self, config: ScenarioConfig):
        self.config = config
        self._rng = random.Random(config.seed)
        self._counter = 0
        self._profiles, self._weights = self._build_mix(config)

    def _build_mix(
        self, config: ScenarioConfig
    ) -> tuple[list[ConditionProfile], list[float]]:
        """Resuelve la mezcla de enfermedades del escenario."""
        if config.condition_weights:
            claves = list(config.condition_weights)
            pesos = [config.condition_weights[k] for k in claves]
        else:
            claves = list(CONDITIONS)
            pesos = [1.0] * len(claves)
        profiles = [CONDITIONS[k] for k in claves]
        return profiles, pesos

    def arrivals_for_turn(self, turn: int, arrival_multiplier: float = 1.0) -> list[Patient]:
        """Devuelve los pacientes que llegan en un turno dado.

        `arrival_multiplier` escala la tasa de llegadas (eventos SURGE).
        """
        lam = self.config.arrivals_per_turn * max(0.0, arrival_multiplier)
        n = self._poisson(lam)
        return [self._make_patient(turn) for _ in range(n)]

    def inject_criticals(self, turn: int, count: int, condition_key: str) -> list[Patient]:
        """Crea `count` pacientes criticos de una enfermedad (oleada adversarial).

        El paciente nace con la salud en el extremo bajo de su perfil para que
        llegue ya critico, modelando una oleada de heridos graves.
        """
        profile = get_condition(condition_key)
        pacientes: list[Patient] = []
        for _ in range(count):
            self._counter += 1
            p = Patient.from_condition(
                patient_id=f"E{self._counter:03d}",
                profile=profile,
                rng=self._rng,
                arrival_turn=turn,
            )
            # Forzar estado critico: salud en el minimo del perfil.
            p.health = float(profile.health_range[0])
            p.max_health = p.health
            pacientes.append(p)
        return pacientes

    def _make_patient(self, turn: int) -> Patient:
        profile = self._rng.choices(self._profiles, weights=self._weights, k=1)[0]
        self._counter += 1
        return Patient.from_condition(
            patient_id=f"E{self._counter:03d}",
            profile=profile,
            rng=self._rng,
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
        name="tranquilo",
        arrivals_per_turn=0.8,
        total_beds=6,
        total_doctors=3,
        condition_weights={"leve": 3, "pulmonar": 1, "cardiaca": 1},
    ),
    "saturado": ScenarioConfig(
        name="saturado",
        arrivals_per_turn=2.4,
        total_beds=5,
        total_doctors=2,
        # Oleada con muchos criticos: cardiacas, traumas y sepsis.
        condition_weights={"cardiaca": 2, "trauma": 2, "sepsis": 2, "pulmonar": 1, "leve": 1},
    ),
    "afluencia": ScenarioConfig(
        name="afluencia",
        # Dificultad intermedia entre 'tranquilo' y los escenarios de crisis:
        # mas ritmo y mezcla mas grave, pero sin eventos adversariales.
        arrivals_per_turn=1.6,
        total_beds=5,
        total_doctors=3,
        condition_weights={"leve": 2, "pulmonar": 2, "cardiaca": 1, "sepsis": 1},
    ),
    # --- Escenarios adversariales (Fase 4) ---
    "crisis": ScenarioConfig(
        name="crisis",
        arrivals_per_turn=1.2,
        total_beds=5,
        total_doctors=2,
        condition_weights={"cardiaca": 2, "trauma": 1, "sepsis": 2, "pulmonar": 2, "leve": 3},
        events=[
            # Pico de llegadas x3 en los turnos 10-16.
            AdversarialEvent(
                type=EventType.SURGE, start_turn=10, end_turn=16,
                magnitude=3.0, label="pico de llegadas",
            ),
            # Accidente con 5 traumas criticos de golpe en el turno 12.
            AdversarialEvent(
                type=EventType.MASS_CASUALTY, start_turn=12,
                magnitude=5, condition_key="trauma", label="multiples traumas",
            ),
        ],
    ),
    "apagon": ScenarioConfig(
        name="apagon",
        arrivals_per_turn=1.8,
        total_beds=5,
        total_doctors=2,
        condition_weights={"cardiaca": 2, "sepsis": 2, "pulmonar": 2, "leve": 2},
        events=[
            # Caida del sistema diagnostico (EHR/TAC) en los turnos 8-18.
            AdversarialEvent(
                type=EventType.RESOURCE_FAILURE, start_turn=8, end_turn=18,
                label="diagnostico caido",
            ),
        ],
    ),
}


def get_scenario(name: str) -> ScenarioConfig:
    """Devuelve un escenario por nombre, o lanza ValueError si no existe."""
    try:
        return SCENARIOS[name]
    except KeyError:
        disponibles = ", ".join(sorted(SCENARIOS))
        raise ValueError(f"Escenario '{name}' no existe. Disponibles: {disponibles}")
