"""Interfaz de linea de comandos de MiniHospital.

Punto de entrada para jugar, comparar agentes y lanzar la interfaz web desde la
terminal.

Uso:
  python -m minihospital.cli web                 # interfaz web en el navegador
  python -m minihospital.cli scenarios           # lista escenarios y eventos
  python -m minihospital.cli conditions          # perfiles de enfermedad
  python -m minihospital.cli play --scenario base --agent ia
  python -m minihospital.cli play --scenario saturado --agent humano
  python -m minihospital.cli tournament --scenario saturado --agents ia regla
  python -m minihospital.cli record --scenario base --agent ia
"""

from __future__ import annotations

import argparse
from dataclasses import replace

from .arena import format_comparison, run_tournament, winner
from .engine import run_simulation
from .models import InfoLevel
from .scenarios import SCENARIOS, get_scenario
from .scoring import format_scoreboard


def _parse_mode(mode: str | None) -> InfoLevel | None:
    """Traduce la opcion --mode a un InfoLevel, o None para usar el del agente."""
    if mode is None:
        return None
    return InfoLevel(mode)


def _cmd_play(args: argparse.Namespace) -> int:
    from .agents import make_agent

    config = get_scenario(args.scenario)
    if args.seed is not None:
        config = replace(config, seed=args.seed)
    agent = make_agent(args.agent)
    info_level = _parse_mode(args.mode)
    modo = (info_level or agent.info_level).value
    print(f"Escenario '{config.name}' | agente '{agent.name}' | modo info '{modo}' | "
          f"camas {config.total_beds} | medicos {config.total_doctors} | "
          f"turnos {config.total_turns}")
    result = run_simulation(config, agent, verbose=args.verbose, info_level=info_level)
    print()
    print(format_scoreboard(result.scoreboard, title=f"MARCADOR ({agent.name})"))
    return 0


def _cmd_tournament(args: argparse.Namespace) -> int:
    config = get_scenario(args.scenario)
    if args.seed is not None:
        config = replace(config, seed=args.seed)
    info_level = _parse_mode(args.mode)
    nota = f" | modo info '{info_level.value}'" if info_level else ""
    print(f"Torneo en escenario '{config.name}' (misma semilla para todos){nota}\n")
    resultados = run_tournament(
        config, args.agents, verbose=args.verbose, info_level=info_level
    )
    print(format_comparison(resultados))
    ganador = winner(resultados)
    print(f"\nGanador: '{ganador.agent_name}' "
          f"(score {ganador.scoreboard.composite_score}/100, "
          f"{ganador.scoreboard.saved} salvados).")
    return 0


def _cmd_scenarios(_: argparse.Namespace) -> int:
    print("Escenarios disponibles:")
    for name, cfg in SCENARIOS.items():
        mezcla = cfg.condition_weights or "uniforme (todas)"
        print(f"  {name:<10} camas {cfg.total_beds} | medicos {cfg.total_doctors} | "
              f"llegadas/turno {cfg.arrivals_per_turn} | turnos {cfg.total_turns}")
        print(f"             enfermedades: {mezcla}")
        for ev in cfg.events:
            fin = ev.end_turn if ev.end_turn else ev.start_turn
            rango = f"t{ev.start_turn}" if fin == ev.start_turn else f"t{ev.start_turn}-{fin}"
            print(f"             [!] {ev.label or ev.type.value} ({rango})")
    return 0


def _cmd_conditions(_: argparse.Namespace) -> int:
    from .conditions import CONDITIONS

    print("Perfiles de enfermedad:")
    for p in CONDITIONS.values():
        print(f"  {p.name:<9} ESI {p.esi} | salud {p.health_range} | "
              f"deterioro/turno {p.deterioration_range} | "
              f"trat. {p.treatment_turns_range}t | ventana oro {p.golden_window}t")
        print(f"             sintoma: {p.symptom}")
    return 0


def _cmd_record(args: argparse.Namespace) -> int:
    from .agents import make_agent
    from .replay import record_game

    config = get_scenario(args.scenario)
    if args.seed is not None:
        config = replace(config, seed=args.seed)
    agent = make_agent(args.agent)
    info_level = _parse_mode(args.mode)
    path = record_game(config, agent, info_level=info_level)
    print(f"Partida grabada en: {path}")
    print("El archivo JSON contiene cada turno (estado, pronosticos, decision, "
          "eventos) y el marcador final, listo para un front.")
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    from .web_server import main as web_main
    web_main(["--port", str(args.port)])
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minihospital",
        description="MiniHospital: urgencias por turnos donde una IA decide a quien atender.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_play = sub.add_parser("play", help="Juega una partida con un solo agente.")
    p_play.add_argument("--scenario", default="base", help="Nombre del escenario.")
    p_play.add_argument("--agent", default="ia", help="Agente: ia, regla o humano.")
    p_play.add_argument("--mode", choices=["full", "triage", "blind"], default=None,
                        help="Nivel de informacion. Por defecto: el del agente "
                             "(ia=full, regla/humano=triage).")
    p_play.add_argument("--seed", type=int, default=None, help="Semilla reproducible.")
    p_play.add_argument("--verbose", action="store_true", help="Muestra cada turno.")
    p_play.set_defaults(func=_cmd_play)

    p_tour = sub.add_parser("tournament", help="Enfrenta varios agentes.")
    p_tour.add_argument("--scenario", default="saturado", help="Nombre del escenario.")
    p_tour.add_argument("--agents", nargs="+", default=["ia", "regla"],
                        help="Lista de agentes a enfrentar.")
    p_tour.add_argument("--mode", choices=["full", "triage", "blind"], default=None,
                        help="Fuerza el nivel de informacion para todos los agentes.")
    p_tour.add_argument("--seed", type=int, default=None, help="Semilla reproducible.")
    p_tour.add_argument("--verbose", action="store_true", help="Muestra cada turno.")
    p_tour.set_defaults(func=_cmd_tournament)

    p_sc = sub.add_parser("scenarios", help="Lista los escenarios disponibles.")
    p_sc.set_defaults(func=_cmd_scenarios)

    p_cond = sub.add_parser("conditions", help="Lista los perfiles de enfermedad.")
    p_cond.set_defaults(func=_cmd_conditions)

    p_rec = sub.add_parser("record", help="Graba una partida en runs/ como JSON (para el front).")
    p_rec.add_argument("--scenario", default="saturado", help="Nombre del escenario.")
    p_rec.add_argument("--agent", default="ia", help="Agente: ia, regla o humano.")
    p_rec.add_argument("--mode", choices=["full", "triage", "blind"], default=None,
                       help="Nivel de informacion (por defecto: el del agente).")
    p_rec.add_argument("--seed", type=int, default=None, help="Semilla reproducible.")
    p_rec.set_defaults(func=_cmd_record)

    p_web = sub.add_parser("web", help="Abre el servidor web local 2D.")
    p_web.add_argument("--port", type=int, default=8000)
    p_web.set_defaults(func=_cmd_web)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
