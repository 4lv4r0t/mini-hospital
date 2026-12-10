"""Arena: enfrenta varios agentes sobre el mismo escenario.

Parte del ROL B (compañero), apoyada en el motor del ROL A. Corre cada agente
sobre una COPIA identica del escenario (misma semilla) para que la comparacion
sea justa, y devuelve los marcadores para ponerlos lado a lado.

Es la base del modo "IA vs regla vs humano" del enunciado.
"""

from __future__ import annotations

from dataclasses import replace

from .agents import Agent, make_agent
from .engine import SimulationResult, run_simulation
from .models import InfoLevel
from .scenarios import ScenarioConfig


def run_tournament(
    config: ScenarioConfig,
    agent_names: list[str],
    verbose: bool = False,
    info_level: InfoLevel | None = None,
) -> list[SimulationResult]:
    """Ejecuta cada agente sobre el mismo escenario y semilla.

    Devuelve un resultado por agente, en el mismo orden que `agent_names`.
    Si se pasa `info_level`, fuerza ese modo de informacion para todos.
    """
    resultados: list[SimulationResult] = []
    for name in agent_names:
        # Copia del config para que todos partan de condiciones identicas.
        cfg = replace(config)
        agent: Agent = make_agent(name)
        resultados.append(
            run_simulation(cfg, agent, verbose=verbose, info_level=info_level)
        )
    return resultados


def format_comparison(resultados: list[SimulationResult]) -> str:
    """Formatea una tabla comparativa de los marcadores de cada agente."""
    cabecera = (
        f"{'agente':<10}{'salvados':>10}{'fallec.':>10}"
        f"{'superv.':>10}{'espera':>10}{'sat.pico':>10}"
    )
    lineas = [cabecera, "-" * len(cabecera)]
    for r in resultados:
        b = r.scoreboard
        lineas.append(
            f"{r.agent_name:<10}{b.saved:>10}{b.deceased:>10}"
            f"{b.survival_rate:>9.0%}{b.avg_wait_to_treatment:>10.1f}"
            f"{b.peak_occupancy:>9.0%}"
        )
    return "\n".join(lineas)


def winner(resultados: list[SimulationResult]) -> SimulationResult:
    """Devuelve el agente ganador: mas salvados, desempatando por menos espera."""
    return max(
        resultados,
        key=lambda r: (r.scoreboard.saved, -r.scoreboard.avg_wait_to_treatment),
    )
