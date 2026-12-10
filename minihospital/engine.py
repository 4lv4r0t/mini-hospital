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

    def run(self) -> SimulationResult:
        """Ejecuta todos los turnos y devuelve el resultado."""
        for turn in range(1, self.config.total_turns + 1):
            self._step(turn)

        board = self._tracker.finalize(self._patients)
        return SimulationResult(
            scenario=self.config.name,
            agent_name=self.agent.name,
            scoreboard=board,
            patients=self._patients,
        )

    def _step(self, turn: int) -> None:
        # 0. Eventos adversariales activos en este turno.
        effects = effects_for_turn(self.config.events, turn)
        self._last_effects = effects
        self._station.out_of_service = effects.diagnostics_down

        # 1. Llegadas (con posible pico) y oleada de criticos inyectada.
        self._patients.extend(
            self._generator.arrivals_for_turn(turn, effects.arrival_multiplier)
        )
        if effects.inject_criticals:
            self._patients.extend(
                self._generator.inject_criticals(
                    turn, effects.inject_criticals, effects.inject_condition
                )
            )

        # 2. La estacion diagnostica avanza y confirma pronosticos.
        self._station.process_turn()

        # 3. El agente decide con el pronostico de cada paciente en espera.
        state = self._build_state(turn)
        briefings = self._build_briefings(state)
        free = state.free_beds
        test_slots = self._free_test_slots()
        decision = self.agent.decide(state, briefings, free, test_slots)

        # 4. Se aplican las ordenes: primero pruebas, luego ingresos.
        self._order_tests(decision.order_tests)
        self._admit(decision.admit, turn)

        # 5. Tratamientos y deterioro.
        self._progress(turn)

        # 6. El marcador registra el turno (con el estado ya actualizado).
        self._tracker.record_turn(
            self._build_state(turn),
            diagnostic_utilization=self._station.utilization,
        )

        if self.verbose:
            self._log_turn(turn)

    def _build_state(self, turn: int) -> HospitalState:
        return HospitalState(
            turn=turn,
            total_turns=self.config.total_turns,
            total_beds=self.config.total_beds,
            total_doctors=self.config.total_doctors,
            patients=self._patients,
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
            p.turns_treated += 1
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
