"""Marcador: calcula las metricas duales de una partida.

Parte del ROL B (compañero). Acumula informacion turno a turno y produce un
`Scoreboard` final con las metricas del CES: resultados de pacientes
(salvados, fallecidos, espera media) y eficiencia operativa (saturacion).

El motor llama a `record_turn` en cada turno y a `finalize` al terminar.
"""

from __future__ import annotations

from .models import HospitalState, Patient, PatientStatus, Scoreboard


class ScoreTracker:
    """Acumula metricas a lo largo de una partida."""

    def __init__(self) -> None:
        self._occupancy_samples: list[float] = []
        self._peak_occupancy: float = 0.0

    def record_turn(self, state: HospitalState) -> None:
        """Registra la saturacion de camas en el turno actual."""
        occ = state.occupancy
        self._occupancy_samples.append(occ)
        self._peak_occupancy = max(self._peak_occupancy, occ)

    def finalize(self, patients: list[Patient]) -> Scoreboard:
        """Calcula el marcador final a partir de todos los pacientes."""
        saved = sum(1 for p in patients if p.status == PatientStatus.DISCHARGED)
        deceased = sum(1 for p in patients if p.status == PatientStatus.DECEASED)

        esperas = [p.wait_time for p in patients if p.wait_time is not None]
        avg_wait = sum(esperas) / len(esperas) if esperas else 0.0

        avg_occ = (
            sum(self._occupancy_samples) / len(self._occupancy_samples)
            if self._occupancy_samples
            else 0.0
        )

        return Scoreboard(
            saved=saved,
            deceased=deceased,
            total_patients=len(patients),
            avg_wait_to_treatment=avg_wait,
            peak_occupancy=self._peak_occupancy,
            avg_occupancy=avg_occ,
        )


def format_scoreboard(board: Scoreboard, title: str = "MARCADOR") -> str:
    """Devuelve el marcador formateado como texto para mostrar en terminal."""
    lineas = [
        f"=== {title} ===",
        f"  Pacientes atendidos : {board.total_patients}",
        f"  Salvados            : {board.saved}",
        f"  Fallecidos          : {board.deceased}",
        f"  Tasa de superv.     : {board.survival_rate:.0%}",
        f"  Espera media (trat.): {board.avg_wait_to_treatment:.1f} turnos",
        f"  Saturacion pico     : {board.peak_occupancy:.0%}",
        f"  Saturacion media    : {board.avg_occupancy:.0%}",
    ]
    return "\n".join(lineas)
