"""Perfiles de enfermedad (FASE 1).

Parte del ROL A (motor de pacientes). Cada perfil describe un tipo de urgencia
con identidad propia (cardiaca, pulmonar, trauma, sepsis, leve) para que el
simulador sea gamificado y legible: un humano debe entender de un vistazo a
quien tiene delante.

Cada `ConditionProfile` define:
  - un nombre y un sintoma de presentacion (texto para la UI),
  - el nivel ESI tipico (1 critico .. 5 leve),
  - rangos de salud inicial, deterioro por turno y turnos de tratamiento,
  - una "ventana de oro" (golden window): turnos de margen antes de que el
    cuadro empeore de categoria y el deterioro se acelere. Modela el caso del
    articulo (una embolia que se descompensa si el tratamiento se retrasa).

Solo usa la libreria estandar; es reproducible fijando la semilla del RNG.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ConditionProfile:
    """Plantilla de una enfermedad. Inmutable: se comparte entre pacientes."""

    key: str                 # identificador interno, p. ej. "cardiaca"
    name: str                # nombre legible para la UI
    symptom: str             # sintoma de presentacion (para mostrar al jugador)
    icon: str                # emoji/etiqueta corta para el tablero
    esi: int                 # nivel ESI tipico de este cuadro
    health_range: tuple[int, int]          # salud inicial [min, max]
    deterioration_range: tuple[int, int]   # perdida de salud por turno sin tratar
    treatment_turns_range: tuple[int, int] # turnos de tratamiento para el alta
    golden_window: int       # turnos de margen antes de descompensarse
    # Multiplicador al deterioro cuando se supera la ventana de oro.
    crisis_multiplier: float = 1.8
    # --- Descripcion clinica (para que el agente decida por sintomas) ---
    # Signos que presenta el paciente mientras esta estable/controlado.
    signs: tuple[str, ...] = ()
    # Signos de alarma que aparecen cuando el cuadro se agrava (critico/crisis).
    warning_signs: tuple[str, ...] = ()
    # Que organo/sistema compromete, como contexto breve.
    body_system: str = ""
    # Si el cuadro necesita una prueba confirmatoria para el tratamiento definitivo.
    # Sin diagnostico, el tratamiento funciona pero es menos eficaz (mas lento).
    needs_diagnosis: bool = False

    def roll_health(self, rng: random.Random) -> float:
        return float(rng.randint(*self.health_range))

    def roll_deterioration(self, rng: random.Random) -> float:
        return float(rng.randint(*self.deterioration_range))

    def roll_treatment_turns(self, rng: random.Random) -> int:
        return rng.randint(*self.treatment_turns_range)


# Catalogo de perfiles. Pensado para gamificar: variedad de ESI y de ritmos.
CONDITIONS: dict[str, ConditionProfile] = {
    "cardiaca": ConditionProfile(
        key="cardiaca",
        name="Cardiaca",
        symptom="Dolor toracico agudo",
        icon="corazon",
        esi=1,
        health_range=(45, 65),
        deterioration_range=(10, 15),
        treatment_turns_range=(3, 4),
        golden_window=2,
        crisis_multiplier=2.0,
        body_system="corazon y circulacion",
        signs=("dolor toracico opresivo", "sudoracion fria", "dolor irradiado al brazo"),
        warning_signs=("tension arterial cayendo", "arritmia", "perdida de consciencia"),
        needs_diagnosis=True,
    ),
    "pulmonar": ConditionProfile(
        key="pulmonar",
        name="Pulmonar",
        symptom="Dificultad para respirar",
        icon="pulmon",
        esi=2,
        health_range=(50, 70),
        deterioration_range=(7, 11),
        treatment_turns_range=(2, 3),
        golden_window=3,
        crisis_multiplier=1.9,
        body_system="pulmones y oxigenacion",
        signs=("respiracion agitada", "saturacion de oxigeno baja", "tos"),
        warning_signs=("labios azulados (cianosis)", "uso de musculatura accesoria", "confusion por falta de oxigeno"),
    ),
    "trauma": ConditionProfile(
        key="trauma",
        name="Trauma",
        symptom="Politraumatismo",
        icon="trauma",
        esi=1,
        health_range=(35, 55),
        deterioration_range=(12, 18),
        treatment_turns_range=(3, 5),
        golden_window=1,
        crisis_multiplier=2.2,
        body_system="multiples organos (lesion fisica)",
        signs=("heridas visibles", "dolor intenso", "sangrado"),
        warning_signs=("hemorragia activa", "shock hipovolemico", "tension arterial muy baja"),
        needs_diagnosis=True,
    ),
    "sepsis": ConditionProfile(
        key="sepsis",
        name="Sepsis",
        symptom="Fiebre alta e hipotension",
        icon="sepsis",
        esi=2,
        health_range=(40, 60),
        deterioration_range=(6, 10),
        treatment_turns_range=(3, 4),
        golden_window=2,
        crisis_multiplier=1.7,
        body_system="infeccion generalizada",
        signs=("fiebre alta", "frecuencia cardiaca elevada", "malestar general"),
        warning_signs=("tension arterial en picado", "piel moteada", "desorientacion"),
    ),
    "leve": ConditionProfile(
        key="leve",
        name="Leve",
        symptom="Molestia menor",
        icon="leve",
        esi=4,
        health_range=(80, 100),
        deterioration_range=(0, 2),
        treatment_turns_range=(1, 2),
        golden_window=8,
        crisis_multiplier=1.2,
        body_system="sin compromiso vital",
        signs=("molestia localizada", "constantes normales"),
        warning_signs=("dolor que aumenta", "leve fiebre"),
    ),
}


def get_condition(key: str) -> ConditionProfile:
    """Devuelve un perfil por clave, o lanza ValueError si no existe."""
    try:
        return CONDITIONS[key]
    except KeyError:
        disponibles = ", ".join(sorted(CONDITIONS))
        raise ValueError(f"Enfermedad '{key}' no existe. Disponibles: {disponibles}")
