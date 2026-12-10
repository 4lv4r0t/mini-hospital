"""Motor de pronostico (FASE 2).

Parte del ROL A. Convierte un `Patient` (con sus atributos ocultos) en un
`PatientBriefing`: el contexto que un decisor recibe para decidir. Centraliza
dos ideas que pediste:

  1. Distintos niveles de informacion (modos de juego): un modelo especializado
     recibe el pronostico completo con numeros; un humano, un resumen simple;
     y un modo ciego da solo sintoma y ESI.

  2. Incertidumbre realista: mientras el paciente NO esta diagnosticado, las
     estimaciones (supervivencia, turnos de vida) llevan un MARGEN. Hacer una
     prueba (lab/TAC) lo marca como diagnosticado y el margen desaparece: la
     informacion tiene un coste y mejora la decision.

Determinista salvo por el ruido de estimacion, que usa un RNG sembrado por
paciente para que una misma partida sea reproducible.
"""

from __future__ import annotations

import random

from .models import (
    ClinicalStatus,
    InfoLevel,
    Patient,
    PatientBriefing,
    PrognosisBand,
)

# Margen de incertidumbre (fraccion) cuando el paciente NO esta diagnosticado.
UNDIAGNOSED_MARGIN = 0.25
# Margen residual cuando SI lo esta (una prueba nunca es perfecta, pero es bajo).
DIAGNOSED_MARGIN = 0.05


def _prognosis_band(survival: float) -> PrognosisBand:
    """Traduce una probabilidad de supervivencia a una banda cualitativa."""
    if survival >= 0.75:
        return PrognosisBand.LOW
    if survival >= 0.5:
        return PrognosisBand.MODERATE
    if survival >= 0.25:
        return PrognosisBand.HIGH
    return PrognosisBand.SEVERE


def _true_survival(patient: Patient) -> float:
    """Probabilidad 'real' de salvarse si se le atendiera pronto.

    Heuristica interna del simulador (no es visible al agente): combina salud
    relativa y cuanto margen de vida le queda frente a lo que dura el tratamiento.
    """
    salud_rel = patient.health / patient.max_health if patient.max_health else 0.0
    vida = patient.turns_to_death
    if vida == float("inf"):
        margen = 1.0
    else:
        # Cuanta vida le queda respecto al tratamiento que necesita.
        margen = min(1.0, vida / max(1, patient.treatment_turns + 1))
    survival = 0.5 * salud_rel + 0.5 * margen
    return max(0.0, min(1.0, survival))


def _estimation_rng(patient: Patient) -> random.Random:
    """RNG estable por paciente para que el ruido sea reproducible."""
    return random.Random(hash(("prognosis", patient.id)) & 0xFFFFFFFF)


def build_briefing(patient: Patient, info_level: InfoLevel) -> PatientBriefing:
    """Construye el pronostico que un decisor recibe para este paciente."""
    briefing = PatientBriefing(
        patient_id=patient.id,
        esi=patient.esi,
        condition_name=patient.condition_name,
        symptom=patient.symptom,
        info_level=info_level,
        diagnosed=patient.diagnosed,
    )

    # Modo ciego: solo sintoma y ESI, sin pronostico.
    if info_level == InfoLevel.BLIND:
        return briefing

    # El estado clinico visible esta siempre disponible fuera de BLIND.
    briefing.clinical_status = patient.clinical_status

    # Descripcion clinica para decidir por sintomas (full y triage).
    briefing.signs = patient.active_signs
    briefing.body_system = patient.body_system
    briefing.clinical_picture = patient.clinical_picture
    briefing.needs_diagnosis = patient.needs_diagnosis

    # Valores reales del simulador.
    survival_real = _true_survival(patient)
    vida_real = patient.turns_to_death

    # Incertidumbre: sin diagnostico, perturbamos las estimaciones.
    margin = DIAGNOSED_MARGIN if patient.diagnosed else UNDIAGNOSED_MARGIN
    rng = _estimation_rng(patient)
    ruido = 1.0 + rng.uniform(-margin, margin)

    survival_est = max(0.0, min(1.0, survival_real * ruido))
    vida_est = vida_real if vida_real == float("inf") else max(0.0, vida_real * ruido)

    briefing.survival_estimate = survival_est
    briefing.turns_to_death_estimate = vida_est
    briefing.estimate_margin = margin
    briefing.prognosis_band = _prognosis_band(survival_est)

    # El coste de tratamiento solo se revela con detalle en modo FULL.
    if info_level == InfoLevel.FULL:
        briefing.treatment_turns_estimate = patient.treatment_turns

    return briefing
