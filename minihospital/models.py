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
    signs: tuple[str, ...] = ()
    warning_signs: tuple[str, ...] = ()
    body_system: str = ""
    needs_diagnosis: bool = False
    max_health: float = 100.0
    golden_window: int = 8
    crisis_multiplier: float = 1.2
    arrival_turn: int = 0
    status: PatientStatus = PatientStatus.WAITING
    turns_treated: int = 0
    turns_waiting: int = 0
    in_crisis: bool = False
    had_sequela: bool = False    # True si se trato tarde (en crisis): secuela
    undertreated_progress: float = 0.0  # avance fraccionado si se trata sin diagnostico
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
            signs=profile.signs,
            warning_signs=profile.warning_signs,
            body_system=profile.body_system,
            needs_diagnosis=profile.needs_diagnosis,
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

    @property
    def active_signs(self) -> tuple[str, ...]:
        """Signos clinicos que presenta AHORA, segun su estado.

        Si esta critico o en crisis, aparecen tambien los signos de alarma.
        """
        if self.clinical_status == ClinicalStatus.CRITICAL or self.in_crisis:
            return self.signs + self.warning_signs
        return self.signs

    @property
    def clinical_picture(self) -> str:
        """Descripcion clinica legible para que un agente decida por sintomas."""
        estado = {
            ClinicalStatus.STABLE: "estable",
            ClinicalStatus.DETERIORATING: "empeorando",
            ClinicalStatus.CRITICAL: "critico",
        }[self.clinical_status]
        signos = ", ".join(self.active_signs) if self.active_signs else "sin signos relevantes"
        alarma = " Signos de alarma presentes." if (
            self.clinical_status == ClinicalStatus.CRITICAL or self.in_crisis
        ) else ""
        sistema = f" Compromete {self.body_system}." if self.body_system else ""
        return (f"Paciente {estado} con {self.symptom.lower()}.{sistema} "
                f"Presenta: {signos}.{alarma}")

    def to_dict(self) -> dict:
        """Representacion serializable (JSON) para el front / logs.

        Incluye atributos visibles y derivados. No expone nada que el motor no
        comparta ya via HospitalState.
        """
        vida = self.turns_to_death
        return {
            "id": self.id,
            "esi": self.esi,
            "condition_key": self.condition_key,
            "condition_name": self.condition_name,
            "symptom": self.symptom,
            "icon": self.icon,
            "signs": list(self.active_signs),
            "body_system": self.body_system,
            "clinical_picture": self.clinical_picture,
            "health": round(self.health, 1),
            "max_health": round(self.max_health, 1),
            "clinical_status": self.clinical_status.value,
            "status": self.status.value,
            "in_crisis": self.in_crisis,
            "had_sequela": self.had_sequela,
            "needs_diagnosis": self.needs_diagnosis,
            "turns_to_death": None if vida == float("inf") else round(vida, 1),
            "treatment_turns": self.treatment_turns,
            "turns_treated": self.turns_treated,
            "turns_waiting": self.turns_waiting,
            "arrival_turn": self.arrival_turn,
            "resolved_turn": self.resolved_turn,
            "diagnosed": self.diagnosed,
            "test_pending": self.test_pending,
        }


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
    # --- Descripcion clinica (para decidir por sintomas) ---
    signs: tuple[str, ...] = ()                       # signos activos (None en BLIND)
    body_system: str = ""                             # sistema comprometido
    clinical_picture: str = ""                        # descripcion legible del cuadro
    needs_diagnosis: bool = False                     # conviene prueba antes de tratar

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

    def to_dict(self) -> dict:
        """Representacion serializable (JSON) del pronostico para el front."""
        vida = self.turns_to_death_estimate
        return {
            "patient_id": self.patient_id,
            "esi": self.esi,
            "condition_name": self.condition_name,
            "symptom": self.symptom,
            "info_level": self.info_level.value,
            "clinical_status": self.clinical_status.value if self.clinical_status else None,
            "prognosis_band": self.prognosis_band.value if self.prognosis_band else None,
            "survival_estimate": (
                None if self.survival_estimate is None else round(self.survival_estimate, 3)
            ),
            "turns_to_death_estimate": (
                None if vida is None or vida == float("inf") else round(vida, 1)
            ),
            "estimate_margin": self.estimate_margin,
            "treatment_turns_estimate": self.treatment_turns_estimate,
            "diagnosed": self.diagnosed,
            "signs": list(self.signs),
            "body_system": self.body_system,
            "clinical_picture": self.clinical_picture,
            "needs_diagnosis": self.needs_diagnosis,
            "summary": self.human_summary(),
        }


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
    # --- Recursos de diagnostico (los rellena el motor; opcionales) ---
    diagnostic_capacity: int = 0     # pruebas que la estacion procesa por turno
    diagnostic_in_use: int = 0       # pruebas en proceso/cola ahora mismo
    diagnostic_down: bool = False    # True si la estacion esta fuera de servicio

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
    def doctors_busy(self) -> int:
        """Medicos ocupados: cada medico avanza un tratamiento por turno."""
        return min(len(self.in_treatment), self.total_doctors)

    @property
    def doctors_free(self) -> int:
        """Medicos sin tratamiento asignado este turno."""
        return max(0, self.total_doctors - self.doctors_busy)

    @property
    def occupancy(self) -> float:
        """Saturacion de camas en [0, 1]. 1.0 = hospital lleno."""
        if self.total_beds == 0:
            return 1.0
        return len(self.in_treatment) / self.total_beds

    def to_dict(self) -> dict:
        """Representacion serializable (JSON) del tablero para el front."""
        return {
            "turn": self.turn,
            "total_turns": self.total_turns,
            "total_beds": self.total_beds,
            "total_doctors": self.total_doctors,
            "free_beds": self.free_beds,
            "occupancy": round(self.occupancy, 3),
            "resources": {
                "doctors_total": self.total_doctors,
                "doctors_busy": self.doctors_busy,
                "doctors_free": self.doctors_free,
                "beds_total": self.total_beds,
                "beds_busy": len(self.in_treatment),
                "beds_free": self.free_beds,
                "machines_total": self.diagnostic_capacity,
                "machines_busy": min(self.diagnostic_in_use, self.diagnostic_capacity),
                "machines_free": max(0, self.diagnostic_capacity - self.diagnostic_in_use),
                "machines_down": self.diagnostic_down,
            },
            "patients": [p.to_dict() for p in self.patients],
            "waiting_ids": [p.id for p in self.waiting],
            "in_treatment_ids": [p.id for p in self.in_treatment],
        }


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

    def to_dict(self) -> dict:
        """Representacion serializable (JSON) del marcador para el front."""
        return {
            "saved": self.saved,
            "deceased": self.deceased,
            "total_patients": self.total_patients,
            "survival_rate": round(self.survival_rate, 3),
            "avg_wait_to_treatment": round(self.avg_wait_to_treatment, 2),
            "peak_occupancy": round(self.peak_occupancy, 3),
            "avg_occupancy": round(self.avg_occupancy, 3),
            "avg_length_of_stay": round(self.avg_length_of_stay, 2),
            "throughput": round(self.throughput, 3),
            "diagnostic_utilization": round(self.diagnostic_utilization, 3),
            "total_turns": self.total_turns,
            "composite_score": self.composite_score,
        }
