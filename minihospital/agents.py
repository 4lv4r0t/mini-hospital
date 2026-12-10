"""Agentes de decision: quien decide a que paciente atender.

Nucleo del ROL A (tu parte). Todos los agentes comparten la misma interfaz:
reciben el estado del hospital y devuelven el/los pacientes a ingresar en las
camas libres de este turno. Asi se puede enfrentar cualquier agente contra
cualquier otro sin cambiar el motor.

Contiene:
  - RuleAgent:  regla simple de referencia (el mas grave primero, por ESI).
  - AIAgent:    la "IA" que pondera riesgo de muerte x urgencia x recursos.
  - HumanAgent: deja decidir a una persona por terminal.

La IA es el corazon del proyecto: demuestra que decidir BIEN cuando todo pasa
a la vez no es lo mismo que responder bien a un caso aislado.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .models import HospitalState, Patient

# Etiquetas legibles del estado clinico, para la vista del jugador humano.
_ESTADO_LEGIBLE = {
    "stable": "ESTABLE",
    "deteriorating": "DETERIORANDO",
    "critical": "CRITICO",
}


class Agent(ABC):
    """Interfaz comun de todos los agentes de decision."""

    name: str = "agent"

    @abstractmethod
    def choose(self, state: HospitalState, free_beds: int) -> list[Patient]:
        """Elige a que pacientes en espera ingresar, hasta `free_beds` como maximo.

        Debe devolver una sublista de `state.waiting` con longitud <= free_beds.
        El orden importa: refleja la prioridad del agente.
        """
        raise NotImplementedError


class RuleAgent(Agent):
    """Regla simple: atiende primero al mas grave (ESI mas bajo).

    Ante empate de ESI, atiende al que lleva mas tiempo esperando. Es la
    heuristica clinica clasica de triaje y sirve de linea base para comparar.
    """

    name = "regla"

    def choose(self, state: HospitalState, free_beds: int) -> list[Patient]:
        candidatos = sorted(
            state.waiting,
            key=lambda p: (p.esi, p.arrival_turn),
        )
        return candidatos[:free_beds]


class AIAgent(Agent):
    """IA de triaje con conciencia de recursos.

    En lugar de mirar solo la gravedad, puntua a cada paciente en espera
    combinando tres senales, en linea con las "metricas duales" del CES:

      1. Riesgo de muerte inminente: cuantos turnos le quedan antes de llegar
         a salud 0 si no se le atiende. Menos turnos -> mas urgente.
      2. Rescatabilidad: un paciente que todavia se puede salvar con el
         tratamiento disponible puntua mas que uno practicamente perdido.
      3. Coste de recursos: a igualdad de lo anterior, prefiere tratamientos
         mas cortos para liberar camas antes y poder salvar a mas gente
         (criterio utilitario bajo saturacion, como describe el articulo).

    El resultado es un agente que no solo "responde bien" (reconoce al grave)
    sino que "decide bien" (reparte camas escasas para maximizar vidas).
    """

    name = "ia"

    def __init__(self, resource_weight: float = 0.6):
        # Cuanto pesa ahorrar recursos frente a la urgencia pura.
        self.resource_weight = resource_weight

    def choose(self, state: HospitalState, free_beds: int) -> list[Patient]:
        saturacion = state.occupancy
        puntuados = sorted(
            state.waiting,
            key=lambda p: self._score(p, saturacion),
            reverse=True,
        )
        return puntuados[:free_beds]

    def _score(self, patient: Patient, saturacion: float) -> float:
        # Turnos de vida restantes si no se le atiende (menos = mas urgente).
        # Usa el deterioro EFECTIVO: si ya esta en crisis, cuenta acelerado.
        turnos_de_vida = patient.turns_to_death

        # Urgencia: alta cuando quedan pocos turnos de vida.
        urgencia = 1.0 / (1.0 + turnos_de_vida)

        # Rescatabilidad: ¿sobrevivira hasta el proximo turno de tratamiento?
        # Si el deterioro efectivo lo mata ya, casi no vale la pena.
        salud_al_terminar = patient.health - patient.effective_deterioration
        rescatable = 1.0 if salud_al_terminar > 0 else 0.2

        # Eficiencia de recursos: tratamientos cortos liberan camas antes.
        eficiencia = 1.0 / patient.treatment_turns

        # Bajo saturacion alta, pesa mas la eficiencia de recursos (utilitario).
        peso_recursos = self.resource_weight * saturacion
        return rescatable * (urgencia + peso_recursos * eficiencia)


class HumanAgent(Agent):
    """Deja que una persona decida por terminal.

    Muestra los pacientes en espera y pide los que ingresar. Pensado para el
    modo "humano vs IA" del enunciado.
    """

    name = "humano"

    def choose(self, state: HospitalState, free_beds: int) -> list[Patient]:
        espera = state.waiting
        if not espera:
            return []

        print(f"\n--- Turno {state.turn} | camas libres: {free_beds} "
              f"| saturacion: {state.occupancy:.0%} ---")
        print("Pacientes en espera:")
        for i, p in enumerate(espera):
            turnos_vida = "inf" if p.turns_to_death == float("inf") else f"{p.turns_to_death:.1f}"
            estado = _ESTADO_LEGIBLE.get(p.clinical_status.value, p.clinical_status.value)
            crisis = " [CRISIS]" if p.in_crisis else ""
            print(f"  [{i}] {p.id}  {p.condition_name:<9} ESI {p.esi}  "
                  f"{estado:<13} salud {p.health:4.0f}/{p.max_health:.0f}  "
                  f"vida~{turnos_vida:>4}t  trat.{p.treatment_turns}t{crisis}")
            print(f"       sintoma: {p.symptom}")

        elegidos = self._pedir_indices(len(espera), free_beds)
        return [espera[i] for i in elegidos]

    def _pedir_indices(self, n_espera: int, free_beds: int) -> list[int]:
        while True:
            crudo = input(
                f"Indices a ingresar (max {free_beds}, separados por espacio, "
                f"Enter = ninguno): "
            ).strip()
            if not crudo:
                return []
            try:
                indices = [int(x) for x in crudo.split()]
            except ValueError:
                print("  Entrada invalida: usa numeros separados por espacio.")
                continue
            if any(i < 0 or i >= n_espera for i in indices):
                print(f"  Hay indices fuera de rango [0, {n_espera - 1}].")
                continue
            if len(indices) > free_beds:
                print(f"  Solo hay {free_beds} camas libres.")
                continue
            # Elimina duplicados conservando el orden.
            vistos: list[int] = []
            for i in indices:
                if i not in vistos:
                    vistos.append(i)
            return vistos


# Registro de agentes "automaticos" para el modo torneo.
AGENT_REGISTRY: dict[str, type[Agent]] = {
    "regla": RuleAgent,
    "ia": AIAgent,
}


def make_agent(name: str) -> Agent:
    """Crea un agente por nombre: 'ia', 'regla' o 'humano'."""
    if name == "humano":
        return HumanAgent()
    try:
        return AGENT_REGISTRY[name]()
    except KeyError:
        disponibles = ", ".join(sorted([*AGENT_REGISTRY, "humano"]))
        raise ValueError(f"Agente '{name}' no existe. Disponibles: {disponibles}")
