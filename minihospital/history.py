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
    replay: list | None = None,
    path: Path | str = HISTORY_PATH,
) -> dict:
    """Agrega una partida al historial y la guarda. Devuelve la entrada creada.

    replay: lista de snapshots (uno por turno) para poder reproducir la partida
    despues. Se recorta por seguridad para no inflar el archivo.
    """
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
        "replay": (replay or [])[:60],  # tope de turnos por seguridad
    }
    entries.append(entry)
    entries = entries[-MAX_ENTRIES:]

    # Escritura segura: temporal + replace atomico.
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2))
    os.replace(tmp, path)
    return entry


def get_replay(entry_id: int, path: Path | str = HISTORY_PATH) -> list | None:
    """Devuelve el replay (lista de snapshots) de una partida por id, o None."""
    for e in load_history(path):
        if str(e.get("id")) == str(entry_id):
            return e.get("replay") or None
    return None


def load_history(path: Path | str = HISTORY_PATH) -> list[dict]:
    """Devuelve el historial completo (mas reciente al final)."""
    return _load_raw(Path(path))


def _agg(values: list[float]) -> dict:
    """Estadisticas basicas de una lista de numeros (sin numpy)."""
    if not values:
        return {"avg": 0.0, "min": 0.0, "max": 0.0}
    return {
        "avg": round(sum(values) / len(values), 1),
        "min": round(min(values), 1),
        "max": round(max(values), 1),
    }


def build_benchmark(path: Path | str = HISTORY_PATH) -> dict:
    """Agrega el historial por JUGADOR (label) para comparar rendimiento.

    Devuelve un resumen con:
      - players: una fila por label con nº de partidas y estadisticas de score,
        salvados, fallecidos, supervivencia, espera y saturacion (avg/min/max).
      - totals: KPIs globales (partidas totales, jugadores, mejor jugador).
      - by_scenario: desglose de score medio por escenario y jugador.
    Ordenado por score medio descendente.
    """
    history = load_history(path)
    # Solo entradas validas: deben traer un 'score' tipo dict (el historial es un
    # archivo editable y pueden existir entradas de versiones antiguas o corruptas).
    history = [e for e in history if isinstance(e, dict) and isinstance(e.get("score"), dict)]
    grupos: dict[str, list[dict]] = {}
    for e in history:
        grupos.setdefault(e.get("label") or e.get("agent", "?"), []).append(e)

    players = []
    for label, partidas in grupos.items():
        scores = [p["score"].get("composite_score", 0.0) for p in partidas]
        saved = [p["score"].get("saved", 0) for p in partidas]
        deceased = [p["score"].get("deceased", 0) for p in partidas]
        survival = [p["score"].get("survival_rate", 0.0) * 100 for p in partidas]
        wait = [p["score"].get("avg_wait_to_treatment", 0.0) for p in partidas]
        occ = [p["score"].get("avg_occupancy", 0.0) * 100 for p in partidas]
        # agentes y escenarios usados por este jugador
        agentes = sorted({p.get("agent", "?") for p in partidas})
        escenarios = sorted({p.get("scenario", "?") for p in partidas})
        players.append({
            "label": label,
            "agents": agentes,
            "scenarios": escenarios,
            "games": len(partidas),
            "score": _agg(scores),
            "saved": _agg(saved),
            "deceased": _agg(deceased),
            "survival": _agg(survival),
            "wait": _agg(wait),
            "occupancy": _agg(occ),
            "last_played": max((p.get("played_at", "") for p in partidas), default=""),
        })
    players.sort(key=lambda r: (r["score"]["avg"], r["saved"]["avg"]), reverse=True)

    # Desglose score medio por escenario x jugador.
    by_scenario: dict[str, dict[str, float]] = {}
    for e in history:
        sc = e.get("scenario", "?")
        lb = e.get("label") or e.get("agent", "?")
        by_scenario.setdefault(sc, {}).setdefault(lb, [])
        by_scenario[sc][lb].append(e["score"].get("composite_score", 0.0))
    by_scenario_avg = {
        sc: {lb: round(sum(v) / len(v), 1) for lb, v in labels.items()}
        for sc, labels in by_scenario.items()
    }

    best = players[0]["label"] if players else None
    return {
        "players": players,
        "totals": {
            "games": len(history),
            "players": len(grupos),
            "best_player": best,
            "best_score": players[0]["score"]["avg"] if players else 0.0,
        },
        "by_scenario": by_scenario_avg,
    }


def clear_history(path: Path | str = HISTORY_PATH) -> None:
    """Borra el historial (util para empezar un benchmark limpio)."""
    p = Path(path)
    if p.exists():
        p.unlink()
