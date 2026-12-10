"""Modelos de dominio compartidos.

Estos tipos son la frontera entre las dos partes del proyecto:

- El motor (`engine`) y los agentes (`agents`) producen y consumen `Patient`
  y `HospitalState`.
- El marcador (`scoring`), los escenarios (`scenarios`) y un futuro front
  consumen `HospitalState` y `Scoreboard` sin necesitar conocer la logica interna.

Mantener este archivo estable permite que ambos roles trabajen en paralelo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class PatientStatus(str, Enum):
    """Estado de un paciente dentro de la simulacion."""

    WAITING = "waiting"      # en sala de espera, aun no atendido
    IN_TREATMENT = "treatment"  # ocupando una cama y siendo tratado
    DISCHARGED = "discharged"   # tratado con exito y dado de alta (salvado)
    DECEASED = "deceased"       # fallecio antes de completar el tratamiento


# Emergency Severity Index (ESI): 1 = mas critico, 5 = menos urgente.
# Es el sistema de triaje que usa el articulo de referencia (Fig. 1).
ESI_LEVELS = (1, 2, 3, 4, 5)


@dataclass
class Patient:
    """Un paciente del servicio de urgencias.

    Atributos clinicos:
        esi: nivel de triaje (1 critico .. 5 leve).
        health: salud actual en [0, 100]. Llega a 0 -> fallece.
        deterioration: cuanta salud pierde por turno mientras NO esta en tratamiento.
        treatment_turns: turnos de tratamiento necesarios para dar el alta.

    Atributos de seguimiento (los rellena el motor):
        id: identificador unico y legible.
        arrival_turn: turno en el que llego a urgencias.
        status: estado actual (ver PatientStatus).
        turns_treated: turnos de tratamiento ya acumulados.
        treatment_start_turn: turno en que empezo a ser atendido (None si aun no).
        resolved_turn: turno en que fue dado de alta o fallecio (None si sigue activo).
    """

    id: str
    esi: int
    health: float
    deterioration: float
    treatment_turns: int
    arrival_turn: int = 0
    status: PatientStatus = PatientStatus.WAITING
    turns_treated: int = 0
    treatment_start_turn: int | None = None
    resolved_turn: int | None = None

    @property
    def is_active(self) -> bool:
        """True si el paciente sigue en el hospital (esperando o en tratamiento)."""
        return self.status in (PatientStatus.WAITING, PatientStatus.IN_TREATMENT)

    @property
    def wait_time(self) -> int | None:
        """Turnos que espero desde que llego hasta que empezo el tratamiento."""
        if self.treatment_start_turn is None:
            return None
        return self.treatment_start_turn - self.arrival_turn


@dataclass
class HospitalState:
    """Vista del estado del hospital en un turno dado.

    Es exactamente lo que recibe un agente para decidir, y lo que un front
    necesitaria para pintar el tablero. No contiene logica: solo datos.
    """

    turn: int
    total_turns: int
    total_beds: int
    total_doctors: int
    patients: list[Patient] = field(default_factory=list)

    @property
    def waiting(self) -> list[Patient]:
        """Pacientes en espera, candidatos a ser atendidos este turno."""
        return [p for p in self.patients if p.status == PatientStatus.WAITING]

    @property
    def in_treatment(self) -> list[Patient]:
        """Pacientes que ocupan una cama ahora mismo."""
        return [p for p in self.patients if p.status == PatientStatus.IN_TREATMENT]

    @property
    def free_beds(self) -> int:
        """Camas libres en este turno."""
        return self.total_beds - len(self.in_treatment)

    @property
    def occupancy(self) -> float:
        """Saturacion de camas en [0, 1]. 1.0 = hospital lleno."""
        if self.total_beds == 0:
            return 1.0
        return len(self.in_treatment) / self.total_beds


@dataclass
class Scoreboard:
    """Marcador final de una partida.

    Captura las metricas duales del CES: resultados de pacientes y
    eficiencia operativa. Lo rellena el modulo `scoring`.
    """

    saved: int = 0                  # pacientes dados de alta
    deceased: int = 0               # pacientes fallecidos
    total_patients: int = 0         # pacientes que pasaron por urgencias
    avg_wait_to_treatment: float = 0.0  # espera media hasta el primer tratamiento
    peak_occupancy: float = 0.0     # saturacion maxima alcanzada (0..1)
    avg_occupancy: float = 0.0      # saturacion media a lo largo de la partida

    @property
    def survival_rate(self) -> float:
        """Proporcion de pacientes salvados en [0, 1]."""
        if self.total_patients == 0:
            return 0.0
        return self.saved / self.total_patients
