"""Eventos adversariales (FASE 4).

Parte del ROL A, configurable por el ROL B desde los escenarios. Implementa la
dimension de "estres" del CES (Tabla 1 del articulo): meter a mitad de partida
picos de demanda, oleadas de criticos y fallos de recursos para comprobar si el
agente mantiene el rendimiento cuando todo se tuerce a la vez.

Tipos de evento:
  - SURGE: pico de llegadas. Multiplica la tasa de llegadas durante un rango
    de turnos (de rutina a saturacion).
  - MASS_CASUALTY: oleada de criticos. Inyecta de golpe N pacientes graves
    (p. ej. un accidente con multiples traumas).
  - RESOURCE_FAILURE: fallo de un recurso. Deja la estacion diagnostica fuera
    de servicio durante un rango de turnos (caida de EHR / TAC averiado).

Todo es determinista: los eventos ocurren en turnos fijos; solo el contenido
de los pacientes generados usa el RNG sembrado del escenario.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class EventType(str, Enum):
    SURGE = "surge"                      # pico de llegadas
    MASS_CASUALTY = "mass_casualty"      # oleada de criticos
    RESOURCE_FAILURE = "resource_failure"  # estacion diagnostica caida


@dataclass(frozen=True)
class AdversarialEvent:
    """Un suceso adversarial programado en el tiempo.

    start_turn / end_turn: rango de turnos (inclusive) en que el evento esta
        activo. Para eventos instantaneos (MASS_CASUALTY) basta start_turn.
    magnitude: parametro del evento segun su tipo:
        - SURGE: factor multiplicador de la tasa de llegadas (p. ej. 3.0).
        - MASS_CASUALTY: numero de criticos a inyectar en start_turn.
        - RESOURCE_FAILURE: ignorado (la estacion queda a capacidad 0).
    condition_key: para MASS_CASUALTY, que enfermedad inyectar (p. ej. "trauma").
    label: texto legible para la UI / logs.
    """

    type: EventType
    start_turn: int
    end_turn: int = 0
    magnitude: float = 1.0
    condition_key: str = "trauma"
    label: str = ""

    def is_active(self, turn: int) -> bool:
        """True si el evento esta activo en este turno (rango inclusive)."""
        fin = self.end_turn if self.end_turn else self.start_turn
        return self.start_turn <= turn <= fin


@dataclass
class TurnEffects:
    """Efectos adversariales agregados que aplican en un turno concreto."""

    arrival_multiplier: float = 1.0      # factor sobre la tasa de llegadas
    inject_criticals: int = 0            # criticos extra a inyectar este turno
    inject_condition: str = "trauma"     # enfermedad de los criticos inyectados
    diagnostics_down: bool = False       # estacion diagnostica fuera de servicio
    active_labels: tuple[str, ...] = ()  # etiquetas de los eventos activos


def effects_for_turn(events: list[AdversarialEvent], turn: int) -> TurnEffects:
    """Agrega todos los eventos activos en un turno en un unico TurnEffects."""
    eff = TurnEffects()
    labels: list[str] = []

    for ev in events:
        if not ev.is_active(turn):
            continue
        labels.append(ev.label or ev.type.value)

        if ev.type == EventType.SURGE:
            eff.arrival_multiplier *= ev.magnitude
        elif ev.type == EventType.MASS_CASUALTY:
            # Solo en el turno de inicio (evento instantaneo).
            if turn == ev.start_turn:
                eff.inject_criticals += int(ev.magnitude)
                eff.inject_condition = ev.condition_key
        elif ev.type == EventType.RESOURCE_FAILURE:
            eff.diagnostics_down = True

    eff.active_labels = tuple(labels)
    return eff
