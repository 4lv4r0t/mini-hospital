"""Grabacion y reproduccion de partidas (FASE 5).

Parte del ROL B (compañero) / frontera con el front. Conduce una simulacion
turno a turno con la API `step()` y vuelca cada snapshot a un archivo JSON en
`runs/`. Ese archivo es autosuficiente: un front puede cargarlo y animar la
partida sin ejecutar Python ni conocer la logica del motor.

Estructura del JSON:
  {
    "meta": {escenario, agente, modo de info, turnos, resultado...},
    "turns": [ snapshot_turno_1, snapshot_turno_2, ... ],
    "scoreboard": {...marcador final...}
  }
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .agents import Agent
from .engine import Simulation
from .models import InfoLevel
from .scenarios import ScenarioConfig

RUNS_DIR = Path("runs")


def record_game(
    config: ScenarioConfig,
    agent: Agent,
    info_level: InfoLevel | None = None,
    out_dir: Path | str = RUNS_DIR,
) -> Path:
    """Juega una partida completa grabando cada turno y la guarda en disco.

    Devuelve la ruta del archivo JSON generado.
    """
    sim = Simulation(config, agent, info_level=info_level)
    turns: list[dict] = []
    while not sim.is_done:
        snapshot = sim.step()
        turns.append(snapshot.to_dict())

    result = sim.result()
    payload = {
        "meta": {
            "scenario": config.name,
            "agent": agent.name,
            "info_level": sim.info_level.value,
            "total_turns": config.total_turns,
            "total_beds": config.total_beds,
            "total_doctors": config.total_doctors,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        },
        "turns": turns,
        "scoreboard": result.scoreboard.to_dict(),
    }

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    file_path = out_path / f"{config.name}_{agent.name}_{stamp}.json"
    file_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return file_path


def load_game(path: Path | str) -> dict:
    """Carga una partida grabada desde un archivo JSON."""
    return json.loads(Path(path).read_text())
