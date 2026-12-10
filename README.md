# MiniHospital

Juego de urgencias por turnos donde una **IA decide a quién atender primero** con
pocas camas y pocos médicos. Un marcador muestra cuántos pacientes se salvaron y
qué tan saturado quedó el hospital, para poder **enfrentar a una IA contra una
regla simple o contra una persona**.

La meta es comprobar una idea: una buena IA clínica no solo *responde* bien a un
caso aislado, sino que *decide* bien cuando todo pasa a la vez y los recursos son
escasos.

## Origen

Es una versión en miniatura del **Clinical Environment Simulator (CES)** propuesto en:

> Luo, L., Kim, S. E., Zhang, X., *et al.* "A clinical environment simulator for
> dynamic AI evaluation". *Nature Medicine*, vol. 32, 820–827 (marzo 2026).
> DOI: [10.1038/s41591-026-04252-6](https://doi.org/10.1038/s41591-026-04252-6)

Del artículo tomamos tres ideas y las reducimos a lo mínimo jugable:

| Idea del CES | Cómo aparece en MiniHospital |
|---|---|
| *Hospital engine*: camas, personal y equipos como estados dinámicos | Camas y médicos limitados por turno |
| *Patient engine*: la enfermedad progresa según decisiones y demoras | Cada paciente se deteriora mientras espera |
| Triaje por **ESI** (1 = crítico) | Cada paciente tiene un nivel ESI 1–5 |
| **Métricas duales**: resultado del paciente vs. eficiencia operativa | Marcador con salvados/fallecidos **y** saturación |

## Requisitos

- Python 3.10 o superior. **Sin dependencias externas** (solo librería estándar).

## Cómo jugar

```bash
# Ver escenarios disponibles
python -m minihospital.cli scenarios

# Una partida con la IA, mostrando cada turno
python -m minihospital.cli play --scenario saturado --agent ia --verbose

# Jugar tú mismo (decides por terminal)
python -m minihospital.cli play --scenario base --agent humano

# Enfrentar IA vs regla simple sobre el mismo escenario y semilla
python -m minihospital.cli tournament --scenario saturado --agents ia regla
```

Agentes disponibles: `ia`, `regla`, `humano`.

## Estructura del proyecto

```
minihospital/
  models.py      # Tipos compartidos (Patient, HospitalState, Scoreboard) [frontera]
  engine.py      # Motor por turnos: hospital + pacientes            [Rol A]
  agents.py      # Políticas de decisión: IA, regla, humano          [Rol A]
  scenarios.py   # Configuración de partidas y generación de pacientes [Rol B]
  scoring.py     # Marcador y métricas duales                        [Rol B]
  arena.py       # Modo torneo (enfrenta agentes)                    [Rol B]
  cli.py         # Interfaz de terminal                              [Rol B]
tests/
  test_smoke.py  # Pruebas de humo
```

## Pruebas

```bash
python -m unittest discover -s tests
```

## Reparto de trabajo

Ver [`DIVISION_TAREAS.md`](DIVISION_TAREAS.md).
