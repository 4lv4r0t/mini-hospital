"""Marcador: calcula las metricas duales de una partida.

Parte del ROL B (compañero). Acumula informacion turno a turno y produce un
`Scoreboard` final con las metricas del CES:

  - Resultados de pacientes: salvados, fallecidos, espera media hasta tratamiento.
  - Eficiencia operativa: saturacion de camas, estancia media (LOS), throughput
    (altas por turno) y utilizacion del recurso diagnostico.
  - Un score compuesto que combina ambos ejes (ver Scoreboard.composite_score).

El motor llama a `record_turn` en cada turno y a `finalize` al terminar.
"""

from __future__ import annotations

from .models import HospitalState, Patient, PatientStatus, Scoreboard


class ScoreTracker:
    """Acumula metricas a lo largo de una partida."""

    def __init__(self) -> None:
        self._occupancy_samples: list[float] = []
        self._peak_occupancy: float = 0.0
        self._diagnostic_samples: list[float] = []
        self._turns: int = 0

    def record_turn(
        self, state: HospitalState, diagnostic_utilization: float = 0.0
    ) -> None:
        """Registra las metricas operativas del turno actual.

        diagnostic_utilization: fraccion [0,1] de la capacidad diagnostica en uso
        este turno (lo calcula el motor a partir de la estacion).
        """
        self._turns += 1
        occ = state.occupancy
        self._occupancy_samples.append(occ)
        self._peak_occupancy = max(self._peak_occupancy, occ)
        self._diagnostic_samples.append(max(0.0, min(1.0, diagnostic_utilization)))

    def finalize(self, patients: list[Patient]) -> Scoreboard:
        """Calcula el marcador final a partir de todos los pacientes."""
        dados_alta = [p for p in patients if p.status == PatientStatus.DISCHARGED]
        saved = len(dados_alta)
        deceased = sum(1 for p in patients if p.status == PatientStatus.DECEASED)

        esperas = [p.wait_time for p in patients if p.wait_time is not None]
        avg_wait = sum(esperas) / len(esperas) if esperas else 0.0

        avg_occ = _mean(self._occupancy_samples)
        avg_diag = _mean(self._diagnostic_samples)

        # LOS: turnos en cama de cada alta (desde que empezo el tratamiento).
        estancias = [
            p.resolved_turn - p.treatment_start_turn
            for p in dados_alta
            if p.resolved_turn is not None and p.treatment_start_turn is not None
        ]
        avg_los = _mean(estancias)

        throughput = saved / self._turns if self._turns else 0.0

        return Scoreboard(
            saved=saved,
            deceased=deceased,
            total_patients=len(patients),
            avg_wait_to_treatment=avg_wait,
            peak_occupancy=self._peak_occupancy,
            avg_occupancy=avg_occ,
            avg_length_of_stay=avg_los,
            throughput=throughput,
            diagnostic_utilization=avg_diag,
            total_turns=self._turns,
        )


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def format_scoreboard(board: Scoreboard, title: str = "MARCADOR") -> str:
    """Devuelve el marcador formateado como texto para mostrar en terminal."""
    lineas = [
        f"=== {title} ===",
        "  -- Pacientes --",
        f"  Atendidos           : {board.total_patients}",
        f"  Salvados            : {board.saved}",
        f"  Fallecidos          : {board.deceased}",
        f"  Tasa de superv.     : {board.survival_rate:.0%}",
        f"  Espera media (trat.): {board.avg_wait_to_treatment:.1f} turnos",
        "  -- Operativo --",
        f"  Saturacion pico     : {board.peak_occupancy:.0%}",
        f"  Saturacion media    : {board.avg_occupancy:.0%}",
        f"  Estancia media (LOS): {board.avg_length_of_stay:.1f} turnos",
        f"  Throughput          : {board.throughput:.2f} altas/turno",
        f"  Uso diagnostico     : {board.diagnostic_utilization:.0%}",
        "  -- Global --",
        f"  SCORE COMPUESTO     : {board.composite_score}/100",
    ]
    return "\n".join(lineas)
