"""Historial persistente de partidas, para benchmarking de agentes (FASE 6).

Parte del ROL B. Guarda en disco (runs/history.json) el resultado de cada
partida terminada: quien jugo (agente o etiqueta externa), escenario, semilla,
modo de informacion y el marcador completo. Permite comparar el rendimiento de
distintos agentes (IA interna, regla, humano, o un LLM externo via la API) a lo
largo del tiempo, aunque se reinicie el servidor.

Solo libreria estandar; escritura segura (archivo temporal + replace).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

HISTORY_PATH = Path("runs") / "history.json"
MAX_ENTRIES = 500  # recorta el historial para que no crezca sin limite


def _load_raw(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def record_result(
    scenario: str,
    agent: str,
    label: str,
    seed: int,
    info_level: str,
    scoreboard: dict,
    path: Path | str = HISTORY_PATH,
) -> dict:
    """Agrega una partida al historial y la guarda. Devuelve la entrada creada."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = _load_raw(path)

    entry = {
        "id": int(time.time() * 1000),
        "played_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scenario": scenario,
        "agent": agent,
        "label": label or agent,   # quien jugo (etiqueta externa o nombre del agente)
        "seed": seed,
        "info_level": info_level,
        "score": scoreboard,
    }
    entries.append(entry)
    entries = entries[-MAX_ENTRIES:]

    # Escritura segura: temporal + replace atomico.
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2))
    os.replace(tmp, path)
    return entry


def load_history(path: Path | str = HISTORY_PATH) -> list[dict]:
    """Devuelve el historial completo (mas reciente al final)."""
    return _load_raw(Path(path))


def clear_history(path: Path | str = HISTORY_PATH) -> None:
    """Borra el historial (util para empezar un benchmark limpio)."""
    p = Path(path)
    if p.exists():
        p.unlink()
