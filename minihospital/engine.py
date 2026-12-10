"""Motor de simulacion por turnos.

Nucleo del ROL A (tu parte). Combina el "hospital engine" (camas y medicos como
recursos limitados) y el "patient engine" (progresion / deterioro) del CES en
una sola simulacion por turnos.

Flujo de un turno:
  1. Llegan pacientes nuevos (segun el escenario).
  2. El agente decide a quien ingresar en las camas libres.
  3. Avanzan los tratamientos; los pacientes en espera se deterioran.
  4. Se resuelven altas (salud completada) y fallecimientos (salud <= 0).
  5. El marcador registra el estado del turno.

El motor no sabe que agente usa: solo llama a `agent.choose(...)`. Eso permite
enfrentar IA, regla o humano sin tocar este archivo.
"""

from __future__ import annotations

from dataclasses import dataclass

from .agents import Agent
from .models import HospitalState, Patient, PatientStatus, Scoreboard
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

    def __init__(self, config: ScenarioConfig, agent: Agent, verbose: bool = False):
        self.config = config
        self.agent = agent
        self.verbose = verbose
        self._generator = PatientGenerator(config)
        self._tracker = ScoreTracker()
        self._patients: list[Patient] = []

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
        # 1. Llegadas.
        self._patients.extend(self._generator.arrivals_for_turn(turn))

        # 2. El agente asigna camas libres.
        state = self._build_state(turn)
        free = state.free_beds
        if free > 0:
            elegidos = self.agent.choose(state, free)
            self._admit(elegidos, turn)

        # 3. Tratamientos y deterioro.
        self._progress(turn)

        # 4. El marcador registra el turno (con el estado ya actualizado).
        self._tracker.record_turn(self._build_state(turn))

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
        print(
            f"T{turn:02d} | espera {len(state.waiting):2d} "
            f"(criticos {criticos}) | "
            f"camas {len(state.in_treatment)}/{state.total_beds} | "
            f"sat {state.occupancy:.0%}"
        )


def run_simulation(
    config: ScenarioConfig, agent: Agent, verbose: bool = False
) -> SimulationResult:
    """Atajo para crear y ejecutar una simulacion."""
    return Simulation(config, agent, verbose=verbose).run()
