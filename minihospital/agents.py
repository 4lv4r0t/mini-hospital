"""Agentes de decision: quien decide a que paciente atender.

Nucleo del ROL A (tu parte). Todos los agentes comparten la misma interfaz:
reciben el estado del hospital y un PRONOSTICO por paciente (briefings), y
devuelven una `Decision`: a quien ingresar en las camas libres y, opcionalmente,
a quien hacerle una prueba diagnostica para reducir la incertidumbre.

Contiene:
  - RuleAgent:  regla simple de referencia (el mas grave primero, por ESI).
  - AIAgent:    la "IA" que decide sobre el pronostico (survival, vida, recursos)
                y pide pruebas cuando la incertidumbre le hace dudar.
  - HumanAgent: deja decidir a una persona por terminal, con una vista simple.

Cada agente declara el nivel de informacion que recibe (`info_level`): la IA
usa el pronostico completo (FULL); el humano, el resumen de triaje (TRIAGE).

La IA es el corazon del proyecto: demuestra que decidir BIEN cuando todo pasa
a la vez no es lo mismo que responder bien a un caso aislado.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .models import (
    HospitalState,
    InfoLevel,
    Patient,
    PatientBriefing,
    PrognosisBand,
)

# Etiquetas legibles del estado clinico, para la vista del jugador humano.
_ESTADO_LEGIBLE = {
    "stable": "ESTABLE",
    "deteriorating": "DETERIORANDO",
    "critical": "CRITICO",
}


@dataclass
class Decision:
    """Lo que un agente devuelve en un turno.

    admit: pacientes a ingresar en camas libres (el orden es la prioridad).
    order_tests: pacientes a los que pedir una prueba diagnostica este turno.
    """

    admit: list[Patient] = field(default_factory=list)
    order_tests: list[Patient] = field(default_factory=list)


class Agent(ABC):
    """Interfaz comun de todos los agentes de decision."""

    name: str = "agent"
    info_level: InfoLevel = InfoLevel.FULL

    @abstractmethod
    def decide(
        self,
        state: HospitalState,
        briefings: dict[str, PatientBriefing],
        free_beds: int,
        test_slots: int,
    ) -> Decision:
        """Decide a quien ingresar (hasta free_beds) y a quien probar (hasta test_slots).

        `briefings` mapea patient_id -> pronostico, al nivel de info del agente.
        """
        raise NotImplementedError


class RuleAgent(Agent):
    """Regla simple: atiende primero al mas grave (ESI mas bajo).

    Ante empate de ESI, atiende al que lleva mas tiempo esperando. No pide
    pruebas: ignora el pronostico y actua solo por triaje. Es la linea base.
    """

    name = "regla"
    info_level = InfoLevel.TRIAGE

    def decide(self, state, briefings, free_beds, test_slots) -> Decision:
        candidatos = sorted(state.waiting, key=lambda p: (p.esi, p.arrival_turn))
        return Decision(admit=candidatos[:free_beds])


class AIAgent(Agent):
    """IA de triaje que decide sobre el PRONOSTICO del paciente.

    Recibe el pronostico completo (FULL) y puntua a cada paciente combinando:

      1. Urgencia: cuantos turnos de vida estimados le quedan (menos -> mas urgente).
      2. Rescatabilidad: su probabilidad estimada de salvarse. Un paciente casi
         perdido puntua poco; uno recuperable, mucho.
      3. Coste de recursos: a igualdad de lo anterior, prefiere tratamientos mas
         cortos para liberar camas antes (utilitario bajo saturacion).

    Ademas gestiona la INCERTIDUMBRE: si un paciente aun no esta diagnosticado y
    su pronostico cae en una banda dudosa (ni claramente leve ni claramente
    perdido), pide una prueba para decidir mejor en los proximos turnos.
    """

    name = "ia"
    info_level = InfoLevel.FULL

    def __init__(self, resource_weight: float = 0.6):
        # Cuanto pesa ahorrar recursos frente a la urgencia pura.
        self.resource_weight = resource_weight

    def decide(self, state, briefings, free_beds, test_slots) -> Decision:
        saturacion = state.occupancy
        espera = state.waiting

        # Ingresos: ordena por puntuacion de pronostico.
        puntuados = sorted(
            espera,
            key=lambda p: self._score(briefings[p.id], saturacion),
            reverse=True,
        )
        admit = puntuados[:free_beds]

        # Pruebas: para los que NO entran a cama este turno, pide prueba a los
        # que tienen pronostico dudoso y aun no estan diagnosticados.
        order_tests: list[Patient] = []
        if test_slots > 0:
            no_admitidos = puntuados[free_beds:]
            dudosos = [
                p for p in no_admitidos
                if self._es_dudoso(briefings[p.id])
            ]
            order_tests = dudosos[:test_slots]

        return Decision(admit=admit, order_tests=order_tests)

    def _score(self, b: PatientBriefing, saturacion: float) -> float:
        # Sin pronostico (modo BLIND): la IA degrada a triaje por ESI, que es
        # lo mejor que puede hacer a ciegas. ESI bajo (grave) -> mayor prioridad.
        if b.survival_estimate is None:
            return (6 - b.esi) / 6.0

        vida = b.turns_to_death_estimate
        vida = float("inf") if vida is None else vida
        urgencia = 1.0 / (1.0 + vida)

        rescatable = b.survival_estimate

        trat = b.treatment_turns_estimate or 2
        eficiencia = 1.0 / trat

        peso_recursos = self.resource_weight * saturacion
        return rescatable * (urgencia + peso_recursos * eficiencia)

    def _es_dudoso(self, b: PatientBriefing) -> bool:
        """True si vale la pena gastar una prueba para despejar incertidumbre."""
        if b.diagnosed or b.survival_estimate is None:
            return False
        # Cuadros que necesitan confirmacion (trauma, cardiaca): priorizar prueba,
        # porque tratarlos sin diagnostico es menos eficaz.
        if b.needs_diagnosis:
            return True
        # Banda intermedia (moderado/alto) = la info extra puede cambiar la decision.
        return b.prognosis_band in (PrognosisBand.MODERATE, PrognosisBand.HIGH)


class HumanAgent(Agent):
    """Deja que una persona decida por terminal, con una vista simple (TRIAGE).

    Muestra un resumen legible de cada paciente (enfermedad, estado, riesgo) y
    permite ingresar pacientes y, opcionalmente, pedir una prueba con 't'.
    """

    name = "humano"
    info_level = InfoLevel.TRIAGE

    def decide(self, state, briefings, free_beds, test_slots) -> Decision:
        espera = state.waiting
        if not espera:
            return Decision()

        print(f"\n--- Turno {state.turn} | camas libres: {free_beds} "
              f"| pruebas disponibles: {test_slots} "
              f"| saturacion: {state.occupancy:.0%} ---")
        print("Pacientes en espera:")
        for i, p in enumerate(espera):
            b = briefings[p.id]
            marca = ""
            if p.test_pending:
                marca = " (prueba en curso)"
            elif p.diagnosed:
                marca = " (diagnosticado)"
            print(f"  [{i}] {p.id} - {b.human_summary()}{marca}")

        admit_idx = self._pedir_indices(
            len(espera), free_beds, "Indices a INGRESAR"
        )
        test_idx: list[int] = []
        if test_slots > 0:
            test_idx = self._pedir_indices(
                len(espera), test_slots, "Indices a los que PEDIR PRUEBA"
            )

        return Decision(
            admit=[espera[i] for i in admit_idx],
            order_tests=[espera[i] for i in test_idx],
        )

    def _pedir_indices(self, n_espera: int, limite: int, etiqueta: str) -> list[int]:
        while True:
            crudo = input(
                f"{etiqueta} (max {limite}, separados por espacio, "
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
            if len(indices) > limite:
                print(f"  El maximo es {limite}.")
                continue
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
