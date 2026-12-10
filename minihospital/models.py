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
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .conditions import ConditionProfile


class PatientStatus(str, Enum):
    """Estado de un paciente dentro de la simulacion."""

    WAITING = "waiting"      # en sala de espera, aun no atendido
    IN_TREATMENT = "treatment"  # ocupando una cama y siendo tratado
    DISCHARGED = "discharged"   # tratado con exito y dado de alta (salvado)
    DECEASED = "deceased"       # fallecio antes de completar el tratamiento


class ClinicalStatus(str, Enum):
    """Estado clinico VISIBLE del paciente, pensado para humanos (gamificacion).

    Resume la salud en categorias legibles para que un jugador decida de un
    vistazo, sin leer numeros. Se deriva de la salud y la ventana de oro.
    """

    STABLE = "stable"            # salud alta, sin prisa
    DETERIORATING = "deteriorating"  # bajando, conviene atender pronto
    CRITICAL = "critical"        # salud baja o ventana de oro agotada: urgente


# Umbrales de salud (sobre 100) que separan estable / deteriorando / critico.
CRITICAL_HEALTH = 30.0
STABLE_HEALTH = 65.0


# Emergency Severity Index (ESI): 1 = mas critico, 5 = menos urgente.
# Es el sistema de triaje que usa el articulo de referencia (Fig. 1).
ESI_LEVELS = (1, 2, 3, 4, 5)


@dataclass
class Patient:
    """Un paciente del servicio de urgencias.

    Atributos clinicos:
        esi: nivel de triaje (1 critico .. 5 leve).
        health: salud actual en [0, max_health]. Llega a 0 -> fallece.
        deterioration: cuanta salud pierde por turno mientras NO esta en tratamiento.
        treatment_turns: turnos de tratamiento necesarios para dar el alta.
        condition_key: clave del perfil de enfermedad (ver conditions.py).
        condition_name / symptom / icon: datos legibles para la UI.
        max_health: salud de partida, techo al recuperarse con tratamiento.
        golden_window: turnos de margen antes de descompensarse.
        crisis_multiplier: cuanto se acelera el deterioro tras agotar la ventana.

    Atributos de seguimiento (los rellena el motor):
        id: identificador unico y legible.
        arrival_turn: turno en el que llego a urgencias.
        status: estado administrativo (ver PatientStatus).
        turns_treated: turnos de tratamiento ya acumulados.
        turns_waiting: turnos que lleva esperando sin tratamiento.
        in_crisis: True si ya supero la ventana de oro (deterioro acelerado).
        treatment_start_turn: turno en que empezo a ser atendido (None si aun no).
        resolved_turn: turno en que fue dado de alta o fallecio (None si sigue activo).
    """

    id: str
    esi: int
    health: float
    deterioration: float
    treatment_turns: int
    condition_key: str = "leve"
    condition_name: str = "Leve"
    symptom: str = ""
    icon: str = ""
    max_health: float = 100.0
    golden_window: int = 8
    crisis_multiplier: float = 1.2
    arrival_turn: int = 0
    status: PatientStatus = PatientStatus.WAITING
    turns_treated: int = 0
    turns_waiting: int = 0
    in_crisis: bool = False
    treatment_start_turn: int | None = None
    resolved_turn: int | None = None
    # --- Diagnostico (Fase 2) ---
    # diagnosed=True cuando una prueba (lab/TAC) confirmo el pronostico; mientras
    # tanto, el pronostico que ve un agente es ESTIMADO (con incertidumbre).
    diagnosed: bool = False
    test_pending: bool = False   # True si hay una prueba en cola para este paciente

    @classmethod
    def from_condition(
        cls, patient_id: str, profile: "ConditionProfile", rng, arrival_turn: int = 0
    ) -> "Patient":
        """Crea un paciente a partir de un perfil de enfermedad."""
        health = profile.roll_health(rng)
        return cls(
            id=patient_id,
            esi=profile.esi,
            health=health,
            deterioration=profile.roll_deterioration(rng),
            treatment_turns=profile.roll_treatment_turns(rng),
            condition_key=profile.key,
            condition_name=profile.name,
            symptom=profile.symptom,
            icon=profile.icon,
            max_health=health,
            golden_window=profile.golden_window,
            crisis_multiplier=profile.crisis_multiplier,
            arrival_turn=arrival_turn,
        )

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

    @property
    def clinical_status(self) -> ClinicalStatus:
        """Estado clinico visible, derivado de la salud y la ventana de oro."""
        if self.health <= CRITICAL_HEALTH or self.in_crisis:
            return ClinicalStatus.CRITICAL
        if self.health >= STABLE_HEALTH:
            return ClinicalStatus.STABLE
        return ClinicalStatus.DETERIORATING

    @property
    def turns_to_death(self) -> float:
        """Estimacion de turnos de vida restantes sin tratamiento."""
        if self.deterioration <= 0:
            return float("inf")
        return self.health / self.effective_deterioration

    @property
    def effective_deterioration(self) -> float:
        """Deterioro real por turno, acelerado si agoto la ventana de oro."""
        if self.in_crisis:
            return self.deterioration * self.crisis_multiplier
        return self.deterioration


class InfoLevel(str, Enum):
    """Cuanta informacion recibe un decisor sobre cada paciente (modos de juego).

    Permite dar un pronostico rico a un modelo especializado y uno simple a un
    humano, o escenarios mas dificiles con informacion oculta.
    """

    FULL = "full"       # pronostico completo con numeros: para la IA / modelo
    TRIAGE = "triage"   # lo esencial legible: modo humano por defecto
    BLIND = "blind"     # solo sintoma y ESI, sin pronostico: modo dificil


class PrognosisBand(str, Enum):
    """Banda cualitativa de riesgo, legible para humanos."""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    SEVERE = "severe"


@dataclass
class PatientBriefing:
    """Pronostico de un paciente que recibe un agente para decidir.

    Es una VISTA derivada del paciente, no el paciente en si: el agente nunca
    ve los atributos ocultos directamente, solo este resumen. Segun el
    `InfoLevel` trae mas o menos detalle, y segun el estado diagnostico los
    numeros son estimados (con margen) o confirmados.

    Campos siempre presentes (incluso en BLIND):
        patient_id, condition_name, symptom, esi.
    Campos de pronostico (None en BLIND):
        clinical_status, prognosis_band, survival_estimate,
        turns_to_death_estimate, estimate_margin, treatment_turns_estimate,
        diagnosed.
    """

    patient_id: str
    esi: int
    condition_name: str
    symptom: str
    info_level: InfoLevel
    clinical_status: ClinicalStatus | None = None
    prognosis_band: PrognosisBand | None = None
    survival_estimate: float | None = None          # prob. estimada de salvarse [0,1]
    turns_to_death_estimate: float | None = None     # turnos de vida estimados
    estimate_margin: float | None = None             # +/- margen de la estimacion
    treatment_turns_estimate: int | None = None      # coste estimado de tratamiento
    diagnosed: bool = False                           # True si una prueba lo confirmo

    def human_summary(self) -> str:
        """Frase en lenguaje natural para el jugador humano (modo TRIAGE)."""
        if self.info_level == InfoLevel.BLIND:
            return f"{self.condition_name}: {self.symptom}. Triaje ESI {self.esi}."
        estado = {
            ClinicalStatus.STABLE: "estable",
            ClinicalStatus.DETERIORATING: "empeorando",
            ClinicalStatus.CRITICAL: "critico",
        }.get(self.clinical_status, "desconocido")
        riesgo = {
            PrognosisBand.LOW: "riesgo bajo",
            PrognosisBand.MODERATE: "riesgo moderado",
            PrognosisBand.HIGH: "riesgo alto",
            PrognosisBand.SEVERE: "riesgo muy alto",
        }.get(self.prognosis_band, "riesgo desconocido")
        certeza = "confirmado" if self.diagnosed else "estimado"
        return (f"{self.condition_name} ({self.symptom}), ESI {self.esi}: "
                f"{estado}, {riesgo} [{certeza}].")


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

    # --- Resultados de pacientes ---
    saved: int = 0                  # pacientes dados de alta
    deceased: int = 0               # pacientes fallecidos
    total_patients: int = 0         # pacientes que pasaron por urgencias
    avg_wait_to_treatment: float = 0.0  # espera media hasta el primer tratamiento
    # --- Eficiencia operativa ---
    peak_occupancy: float = 0.0     # saturacion maxima de camas (0..1)
    avg_occupancy: float = 0.0      # saturacion media de camas (0..1)
    avg_length_of_stay: float = 0.0  # LOS: estancia media en cama de los dados de alta
    throughput: float = 0.0         # altas por turno
    diagnostic_utilization: float = 0.0  # uso medio de la estacion diagnostica (0..1)
    total_turns: int = 0            # duracion de la partida (turnos)

    @property
    def survival_rate(self) -> float:
        """Proporcion de pacientes salvados en [0, 1]."""
        if self.total_patients == 0:
            return 0.0
        return self.saved / self.total_patients

    @property
    def composite_score(self) -> float:
        """Score compuesto del CES en [0, 100].

        Premia salvar pacientes y penaliza colapsar el sistema. Refleja el
        criterio del articulo: recompensar decisiones que mejoran el cuidado
        SIN comprometer la funcion del sistema, y penalizar sobre-optimizar un
        solo eje. Es una combinacion ponderada, no una verdad clinica.

          - Eje paciente (70%): tasa de supervivencia.
          - Eje operativo (30%): penaliza saturacion media alta y esperas largas.
        """
        eje_paciente = self.survival_rate

        # Penalizacion operativa: saturacion media y espera normalizada.
        # Una espera de ~5 turnos ya se considera mala (normaliza a 1).
        espera_norm = min(1.0, self.avg_wait_to_treatment / 5.0)
        salud_operativa = 1.0 - (0.5 * self.avg_occupancy + 0.5 * espera_norm)
        salud_operativa = max(0.0, salud_operativa)

        score = 0.7 * eje_paciente + 0.3 * salud_operativa
        return round(100 * score, 1)
