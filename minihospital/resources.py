"""Recurso diagnostico con cola (FASE 2).

Parte del ROL A, frontera con el ROL B (escenarios configuran su capacidad).
Modela una estacion de diagnostico (laboratorio / TAC) como las de la Fig. 1
del articulo: capacidad limitada por turno y una cola FIFO. Pedir una prueba
para un paciente lo encola; cuando la estacion lo procesa, el paciente queda
`diagnosed=True` y su pronostico pasa de estimado a confirmado.

Asi la informacion tiene un coste (ocupa la estacion y tarda), que es
justo el cuello de botella que describe el CES.
"""

from __future__ import annotations

from collections import deque

from .models import Patient


class DiagnosticStation:
    """Estacion diagnostica con capacidad por turno y cola FIFO."""

    def __init__(self, name: str, capacity_per_turn: int, turns_to_process: int = 1):
        self.name = name
        self.capacity_per_turn = capacity_per_turn
        self.turns_to_process = turns_to_process
        # Cola de (paciente, turnos de proceso restantes).
        self._queue: deque[tuple[Patient, int]] = deque()

    def request(self, patient: Patient) -> bool:
        """Encola una prueba para el paciente. Devuelve False si ya hay/tuvo una."""
        if patient.diagnosed or patient.test_pending:
            return False
        patient.test_pending = True
        self._queue.append((patient, self.turns_to_process))
        return True

    @property
    def queue_length(self) -> int:
        return len(self._queue)

    @property
    def utilization(self) -> float:
        """Fraccion [0,1] de la capacidad en uso: min(cola, capacidad)/capacidad."""
        if self.capacity_per_turn <= 0:
            return 0.0
        en_proceso = min(len(self._queue), self.capacity_per_turn)
        return en_proceso / self.capacity_per_turn

    def process_turn(self) -> list[Patient]:
        """Avanza un turno de proceso. Devuelve los pacientes recien diagnosticados.

        Solo `capacity_per_turn` pruebas avanzan por turno; el resto espera.
        Las pruebas de pacientes que ya salieron del hospital se descartan.
        """
        diagnosticados: list[Patient] = []
        pendientes: deque[tuple[Patient, int]] = deque()

        procesadas = 0
        while self._queue:
            patient, restantes = self._queue.popleft()

            # Si el paciente ya no esta activo, la prueba se descarta.
            if not patient.is_active:
                patient.test_pending = False
                continue

            if procesadas < self.capacity_per_turn:
                procesadas += 1
                restantes -= 1
                if restantes <= 0:
                    patient.diagnosed = True
                    patient.test_pending = False
                    diagnosticados.append(patient)
                else:
                    pendientes.append((patient, restantes))
            else:
                pendientes.append((patient, restantes))

        self._queue = pendientes
        return diagnosticados
