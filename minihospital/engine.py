"""Motor de simulacion por turnos.

Nucleo del ROL A (tu parte). Combina el "hospital engine" (camas y medicos como
recursos limitados) y el "patient engine" (progresion / deterioro) del CES en
una sola simulacion por turnos.

Flujo de un turno:
  1. Llegan pacientes nuevos (segun el escenario).
  2. La estacion diagnostica avanza y confirma pronosticos pendientes.
  3. El agente decide con el pronostico (briefing) de cada paciente en espera.
  4. Se aplican las ordenes: pruebas diagnosticas e ingresos en camas.
  5. Avanzan los tratamientos; los pacientes en espera se deterioran.
  6. El marcador registra el estado del turno.

El motor no sabe que agente usa: solo llama a `agent.decide(...)`. Eso permite
enfrentar IA, regla o humano sin tocar este archivo.
"""

from __future__ import annotations

from dataclasses import dataclass

from .agents import Agent, Decision
from .adversarial import TurnEffects, effects_for_turn
from .models import (
    HospitalState,
    InfoLevel,
    Patient,
    PatientBriefing,
    PatientStatus,
    Scoreboard,
)
from .prognosis import build_briefing
from .resources import DiagnosticStation
from .scenarios import PatientGenerator, ScenarioConfig
from .scoring import ScoreTracker


@dataclass
class SimulationResult:
    """Resultado de una partida completa."""

    scenario: str
    agent_name: str
    scoreboard: Scoreboard
    patients: list[Patient]


@dataclass
class TurnSnapshot:
    """Foto de un turno, pensada para que un front la consuma y la anime.

    Todo es serializable via `to_dict()`: estado del hospital, pronosticos que
    vio el agente, decision tomada y eventos adversariales activos.
    """

    turn: int
    state: HospitalState
    briefings: dict[str, PatientBriefing]
    admitted_ids: list[str]
    tested_ids: list[str]
    event_labels: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "turn": self.turn,
            "state": self.state.to_dict(),
            "briefings": {pid: b.to_dict() for pid, b in self.briefings.items()},
            "admitted_ids": self.admitted_ids,
            "tested_ids": self.tested_ids,
            "events": list(self.event_labels),
        }


class Simulation:
    """Una partida de MiniHospital para un escenario y un agente dados."""

    def __init__(
        self,
        config: ScenarioConfig,
        agent: Agent,
        verbose: bool = False,
        info_level: InfoLevel | None = None,
    ):
        self.config = config
        self.agent = agent
        self.verbose = verbose
        # El nivel de info puede forzarse (modos de juego); si no, lo fija el agente.
        self.info_level = info_level or agent.info_level
        self._generator = PatientGenerator(config)
        self._tracker = ScoreTracker()
        self._patients: list[Patient] = []
        self._station = DiagnosticStation(
            name="diagnostico",
            capacity_per_turn=config.diagnostic_capacity,
            turns_to_process=config.diagnostic_turns,
        )
        self._last_effects = TurnEffects()
        self._current_turn = 0  # 0 = aun no empezado
        self._finalized: SimulationResult | None = None
        self._pending = None

    @property
    def is_done(self) -> bool:
        """True si ya se ejecutaron todos los turnos."""
        return self._current_turn >= self.config.total_turns

    @property
    def current_turn(self) -> int:
        """Ultimo turno ejecutado (0 si no ha empezado)."""
        return self._current_turn

    def step(self) -> TurnSnapshot:
        """Avanza UN turno y devuelve su snapshot. API para conducir desde un front.

        Lanza RuntimeError si la partida ya termino.
        """
        state, briefings, free, slots = self.prepare_turn()
        return self.finish_turn(self.agent.decide(state, briefings, free, slots))

    def prepare_turn(self):
        """Prepara llegadas y diagnosticos antes de solicitar una decision."""
        if self._pending is not None:
            return self._pending
        if self.is_done:
            raise RuntimeError("La simulacion ya termino; no quedan turnos.")
        turn = self._current_turn + 1
        effects = effects_for_turn(self.config.events, turn)
        self._last_effects = effects
        self._station.out_of_service = effects.diagnostics_down
        self._patients.extend(self._generator.arrivals_for_turn(turn, effects.arrival_multiplier))
        if effects.inject_criticals:
            self._patients.extend(self._generator.inject_criticals(
                turn, effects.inject_criticals, effects.inject_condition))
        self._station.process_turn()
        state = self._build_state(turn)
        self._pending = (state, self._build_briefings(state), state.free_beds, self._free_test_slots())
        return self._pending

    def finish_turn(self, decision: Decision) -> TurnSnapshot:
        """Aplica una decision al turno preparado y registra su resultado."""
        if self._pending is None:
            raise RuntimeError("Primero hay que preparar el turno.")
        state, briefings, free, slots = self._pending
        waiting = {p.id: p for p in state.waiting}
        for selected, limit in ((decision.admit, free), (decision.order_tests, slots)):
            if len(selected) > limit or len({p.id for p in selected}) != len(selected):
                raise ValueError("La decision excede la capacidad o repite pacientes.")
            if any(waiting.get(p.id) is not p for p in selected):
                raise ValueError("La decision contiene pacientes que no estan esperando.")
        turn = state.turn
        self._order_tests(decision.order_tests)
        self._admit(decision.admit, turn)
        self._progress(turn)
        self._tracker.record_turn(self._build_state(turn), diagnostic_utilization=self._station.utilization)
        self._current_turn = turn
        self._pending = None
        if self.verbose:
            self._log_turn(turn)
        return TurnSnapshot(turn, self._build_state(turn), briefings,
                            [p.id for p in decision.admit],
                            [p.id for p in decision.order_tests],
                            self._last_effects.active_labels)

    def run(self) -> SimulationResult:
        """Ejecuta todos los turnos y devuelve el resultado."""
        while not self.is_done:
            self.step()
        return self.result()

    def result(self) -> SimulationResult:
        """Resultado final (marcador + pacientes). Se puede llamar al terminar."""
        if self._finalized is None or not self.is_done:
            board = self._tracker.finalize(self._patients)
            result = SimulationResult(
                scenario=self.config.name,
                agent_name=self.agent.name,
                scoreboard=board,
                patients=self._patients,
            )
            if self.is_done:
                self._finalized = result
            return result
        return self._finalized

    def _build_state(self, turn: int) -> HospitalState:
        return HospitalState(
            turn=turn,
            total_turns=self.config.total_turns,
            total_beds=self.config.total_beds,
            total_doctors=self.config.total_doctors,
            patients=self._patients,
            diagnostic_capacity=self._station.capacity_per_turn,
            diagnostic_in_use=self._station.queue_length,
            diagnostic_down=self._station.out_of_service,
        )

    def _build_briefings(self, state: HospitalState) -> dict[str, PatientBriefing]:
        """Pronostico por paciente en espera, al nivel de info de la partida."""
        return {
            p.id: build_briefing(p, self.info_level)
            for p in state.waiting
        }

    def _free_test_slots(self) -> int:
        """Pruebas que todavia se pueden encolar este turno sin saturar la cola.

        Limita las ordenes nuevas a la capacidad EFECTIVA de la estacion (0 si
        esta caida) para que pedir pruebas tenga un coste real y no sea gratis.
        """
        return max(0, self._station.effective_capacity - self._station.queue_length)

    def _order_tests(self, pacientes: list[Patient]) -> None:
        """Encola pruebas diagnosticas para los pacientes indicados."""
        for p in pacientes:
            if p.status == PatientStatus.WAITING:
                self._station.request(p)

    def _admit(self, elegidos: list[Patient], turn: int) -> None:
        """Ingresa pacientes respetando camas y numero de medicos disponibles.

        Los medicos limitan cuantos tratamientos pueden AVANZAR por turno; aqui
        solo ocupamos camas. El limite de medicos se aplica en `_progress`.
        """
        state = self._build_state(turn)
        libres = state.free_beds
        for p in elegidos:
            if libres <= 0:
                break
            if p.status != PatientStatus.WAITING:
                continue
            p.status = PatientStatus.IN_TREATMENT
            p.treatment_start_turn = turn
            libres -= 1

    def _progress(self, turn: int) -> None:
        # --- Pacientes en espera: cuentan tiempo, se descompensan y se deterioran.
        for p in self._patients:
            if p.status != PatientStatus.WAITING:
                continue
            p.turns_waiting += 1
            # Ventana de oro: superada, el cuadro entra en crisis (deterioro x mult.).
            if not p.in_crisis and p.turns_waiting > p.golden_window:
                p.in_crisis = True
            p.health -= p.effective_deterioration
            if p.health <= 0:
                p.health = 0.0
                p.status = PatientStatus.DECEASED
                p.resolved_turn = turn

        # --- Tratamiento: cada medico avanza un paciente por turno.
        # Priorizamos a los mas graves (ESI, y dentro de ESI al mas critico).
        en_tratamiento = sorted(
            (p for p in self._patients if p.status == PatientStatus.IN_TREATMENT),
            key=lambda p: (p.esi, -p.in_crisis, p.treatment_start_turn or 0),
        )
        for p in en_tratamiento[: self.config.total_doctors]:
            # (b) Secuela por tratamiento tardio: si el paciente llego a esta cama
            # ya en crisis, el cuadro deja secuela y el tratamiento cuesta mas
            # (se registra una sola vez, al primer turno de tratamiento efectivo).
            if p.in_crisis and not p.had_sequela:
                p.had_sequela = True
                p.treatment_turns += 1

            # (b) Diagnostico previo (version suave): si el cuadro requiere prueba
            # confirmatoria y aun no esta diagnosticado, el tratamiento avanza mas
            # lento (solo cuenta medio turno). Tratar a ciegas es menos eficaz.
            if p.needs_diagnosis and not p.diagnosed:
                p.undertreated_progress += 0.5
                avance = int(p.undertreated_progress)
                p.undertreated_progress -= avance
            else:
                avance = 1
            p.turns_treated += avance

            # Tratar estabiliza: el tratamiento frena la crisis y recupera salud
            # de forma gradual (no instantanea), hasta el techo de salud inicial.
            if p.in_crisis:
                p.in_crisis = False  # el tratamiento estabiliza al paciente
            recuperacion = p.deterioration + 0.25 * p.max_health
            p.health = min(p.max_health, p.health + recuperacion)
            if p.turns_treated >= p.treatment_turns:
                p.status = PatientStatus.DISCHARGED
                p.resolved_turn = turn

    def _log_turn(self, turn: int) -> None:
        state = self._build_state(turn)
        criticos = sum(
            1 for p in state.waiting if p.clinical_status.value == "critical"
        )
        alerta = ""
        if self._last_effects.active_labels:
            alerta = "  << " + ", ".join(self._last_effects.active_labels)
        print(
            f"T{turn:02d} | espera {len(state.waiting):2d} "
            f"(criticos {criticos}) | "
            f"camas {len(state.in_treatment)}/{state.total_beds} | "
            f"sat {state.occupancy:.0%}{alerta}"
        )


def run_simulation(
    config: ScenarioConfig,
    agent: Agent,
    verbose: bool = False,
    info_level: InfoLevel | None = None,
) -> SimulationResult:
    """Atajo para crear y ejecutar una simulacion."""
    return Simulation(config, agent, verbose=verbose, info_level=info_level).run()
