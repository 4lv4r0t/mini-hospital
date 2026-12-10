"""Reglas del juego, auto-descriptivas, para que un AGENTE externo las lea.

Expuesto por el servidor web como GET /api/rules. La idea (fiel al articulo
del CES): un agente externo —otra sesion de un asistente de IA, un LLM con
tool-calling, o un script— primero LEE las reglas y el formato de observacion y
accion, y luego juega el bucle observar -> decidir -> avanzar.

Las reglas se derivan del propio codigo (perfiles, escenarios, limites), asi que
no se desincronizan si alguien cambia un parametro.
"""

from __future__ import annotations

from .conditions import CONDITIONS
from .models import CRITICAL_HEALTH, STABLE_HEALTH
from .scenarios import SCENARIOS


def build_rules() -> dict:
    """Devuelve un dict JSON-serializable con TODO lo que un agente necesita saber."""
    return {
        "game": "MiniHospital",
        "role": (
            "Actuas como el medico responsable del triaje en un servicio de "
            "urgencias real. Cada paciente es una vida: razona clinicamente, no "
            "como quien juega por puntos. Aplica criterio de triaje (gravedad, "
            "riesgo vital inmediato, ventana terapeutica) y justifica cada "
            "decision como lo harias en una evaluacion clinica de verdad."
        ),
        "summary": (
            "Simulador de urgencias por turnos. En cada turno llegan pacientes y "
            "decides a quien ingresar en las camas libres y a quien hacer una "
            "prueba diagnostica. Los pacientes se deterioran mientras esperan; el "
            "tratamiento los estabiliza. Hay recursos limitados: camas, medicos y "
            "una estacion de diagnostico."
        ),
        "objective": (
            "Como en la practica clinica real: salvar al mayor numero de pacientes "
            "sin colapsar el servicio. Se mide con un puntaje compuesto (0-100): "
            "70% supervivencia + 30% salud operativa (penaliza saturacion y esperas). "
            "No sacrifiques a un paciente recuperable por uno casi perdido, pero "
            "tampoco agotes recursos de forma que mueran varios por salvar a uno."
        ),
        "clinical_guidance": [
            "Evalua a cada paciente por su cuadro clinico (sintomas, signos, signos "
            "de alarma), no solo por su numero de ESI.",
            "Respeta la ventana terapeutica: un grave que espera de mas entra en "
            "crisis y, aunque lo trates, quedara con secuela (tardara mas en salir).",
            "Algunos cuadros (trauma, cardiaca) necesitan una prueba confirmatoria: "
            "tratarlos sin diagnostico es menos eficaz (mas lento). Pide la prueba.",
            "En saturacion, prioriza de forma utilitaria (el mayor bien para el mayor "
            "numero), como en una situacion de catastrofe real.",
            "Explica tu razonamiento clinico en cada turno: por que ingresas a unos, "
            "por que pides pruebas y a quien dejas esperar y con que riesgo.",
        ],
        "turn_loop": [
            "1. Consulta el estado del turno (observacion).",
            "2. Elige a quien INGRESAR (hasta 'free_beds') y a quien PROBAR (hasta 'test_slots').",
            "3. Envia la decision; el simulador avanza un turno y te devuelve el nuevo estado.",
            "4. Repite hasta que 'done' sea true, luego consulta el marcador final.",
        ],
        "rules": [
            "Camas: solo puede haber 'total_beds' pacientes en tratamiento a la vez.",
            "Medicos: solo 'total_doctors' tratamientos AVANZAN por turno (prioriza ESI mas bajo). "
            "Tener cama no basta si no hay medico libre.",
            "Prueba diagnostica: confirma el pronostico de un paciente (reduce la incertidumbre). "
            "La estacion procesa 'test_slots' pruebas por turno y puede caerse en eventos.",
            "Deterioro: un paciente en espera pierde salud cada turno. Si llega a 0, fallece.",
            "Ventana de oro: si un paciente espera mas turnos que su 'golden_window', entra en "
            "CRISIS y su deterioro se acelera.",
            "Tratamiento: estabiliza y recupera salud gradualmente; al completar sus 'treatment_turns' "
            "el paciente recibe el alta (se salva).",
            "Diagnostico previo: los cuadros con needs_diagnosis=true (trauma, cardiaca) se tratan "
            "mas lento si no tienen prueba confirmada; pide la prueba antes de tratarlos.",
            "Secuela: tratar a un paciente que ya entro en crisis cuesta un turno extra; cogerlo a "
            "tiempo (dentro de su ventana) lo evita.",
            "La guardia termina al agotar los turnos. Los que sigan en espera o tratamiento quedan "
            "pendientes (ni salvados ni fallecidos).",
        ],
        "esi": {
            "description": "Emergency Severity Index: nivel de triaje. 1 = mas critico, 5 = mas leve.",
            "levels": {1: "critico", 2: "grave", 3: "moderado", 4: "leve", 5: "muy leve"},
        },
        "clinical_status": {
            "description": "Estado clinico visible del paciente, derivado de su salud.",
            "values": {
                "stable": f"salud alta (>= {STABLE_HEALTH:.0f}): sin prisa",
                "deteriorating": "salud intermedia: conviene atender pronto",
                "critical": f"salud baja (<= {CRITICAL_HEALTH:.0f}) o en crisis: urgente",
            },
        },
        "conditions": {
            c.key: {
                "name": c.name,
                "symptom": c.symptom,
                "typical_esi": c.esi,
                "body_system": c.body_system,
                "signs": list(c.signs),
                "warning_signs": list(c.warning_signs),
                "deterioration_per_turn": list(c.deterioration_range),
                "treatment_turns": list(c.treatment_turns_range),
                "golden_window": c.golden_window,
                "note": "Entra en crisis (deterioro x %.1f) si espera mas que golden_window. "
                        "Los warning_signs aparecen cuando esta critico o en crisis."
                        % c.crisis_multiplier,
            }
            for c in CONDITIONS.values()
        },
        "scenarios": {
            name: {
                "beds": c.total_beds,
                "doctors": c.total_doctors,
                "turns": c.total_turns,
                "arrivals_per_turn": c.arrivals_per_turn,
                "events": [e.label or e.type.value for e in c.events],
            }
            for name, c in SCENARIOS.items()
        },
        "observation_format": {
            "description": "Lo que recibes cada turno. Un agente deberia mirar sobre todo "
                           "'queue': los pacientes en espera con su pronostico (briefing).",
            "state": {
                "turn": "turno actual",
                "total_turns": "duracion de la guardia",
                "total_beds / total_doctors": "recursos del hospital",
                "free_beds": "camas libres AHORA (maximo que puedes ingresar este turno)",
                "occupancy": "saturacion de camas 0..1",
                "waiting_ids / in_treatment_ids": "IDs por estado",
                "resources": "estado de recursos: doctors_busy/free, beds_busy/free, "
                             "machines_busy/free (estacion diagnostica) y machines_down "
                             "(true si esta caida). Util para decidir sin malgastar recursos.",
            },
            "test_slots": "pruebas que puedes solicitar este turno",
            "events": "lista de eventos de crisis activos (puede estar vacia)",
            "queue_item": {
                "id": "identificador del paciente, p.ej. 'E012'",
                "condition_name / symptom": "enfermedad y sintoma",
                "body_system": "sistema u organo comprometido",
                "signs": "lista de signos clinicos que presenta AHORA (incluye signos "
                         "de alarma si esta critico). Decide tambien por estos sintomas.",
                "clinical_picture": "descripcion legible del cuadro clinico actual",
                "esi": "triaje 1-5",
                "clinical_status": "stable | deteriorating | critical",
                "prognosis_band": "low | moderate | high | severe (riesgo estimado)",
                "survival_estimate": "prob. estimada de salvarse 0..1 (null en modo blind)",
                "turns_to_death_estimate": "turnos de vida estimados sin tratar (null = sin riesgo)",
                "diagnosed": "true si una prueba ya confirmo su pronostico",
                "turns_waiting": "turnos que lleva esperando",
            },
        },
        "action_format": {
            "description": "Lo que envias para avanzar el turno. Solo IDs de pacientes en espera.",
            "admit": "lista de IDs a ingresar en cama (longitud <= free_beds)",
            "tests": "lista de IDs a los que pedir prueba (longitud <= test_slots)",
            "example": {"admit": ["E012", "E014"], "tests": ["E015"]},
        },
        "strategy_hints": [
            "Prioriza a quien puede morir pronto PERO todavia es rescatable (survival_estimate alto).",
            "Un paciente ya casi perdido puede no merecer una cama escasa frente a varios rescatables.",
            "Cuando el hospital esta saturado, tratamientos cortos liberan camas antes y salvan a mas gente.",
            "Pide prueba a los cuadros que la necesitan (needs_diagnosis) y a los dudosos (banda moderate/high).",
            "Vigila 'golden_window': no dejes que un grave entre en crisis por esperar de mas (deja secuela).",
        ],
    }


def rules_as_text() -> str:
    """Version en texto plano de las reglas, para pegar directamente a un agente."""
    r = build_rules()
    lines = [
        f"# {r['game']} — reglas para agentes",
        "",
        f"TU ROL: {r['role']}",
        "",
        r["summary"],
        "",
        f"OBJETIVO: {r['objective']}",
        "",
        "## Criterio clinico",
        *[f"  - {s}" for s in r["clinical_guidance"]],
        "",
        "## Bucle de juego",
        *[f"  {s}" for s in r["turn_loop"]],
        "",
        "## Reglas",
        *[f"  - {s}" for s in r["rules"]],
        "",
        "## ESI (triaje)",
        f"  {r['esi']['description']}",
        "",
        "## Estado clinico",
        *[f"  {k}: {v}" for k, v in r["clinical_status"]["values"].items()],
        "",
        "## Enfermedades",
        *[f"  {c['name']} (ESI {c['typical_esi']}): {c['symptom']}. "
          f"signos: {', '.join(c['signs'])}; alarma: {', '.join(c['warning_signs'])}. "
          f"deterioro/turno {c['deterioration_per_turn']}, trat. {c['treatment_turns']}t, "
          f"ventana oro {c['golden_window']}t"
          for c in r["conditions"].values()],
        "",
        "## Como observar",
        "  Cada turno recibes 'state' (turno, camas, free_beds, occupancy, resources),",
        "  'test_slots', 'events' y 'queue' (pacientes en espera con pronostico, signos",
        "  y clinical_picture). 'resources' trae medicos y maquinas ocupados/libres.",
        "",
        "## Como actuar",
        "  Envia {\"admit\": [ids...], \"tests\": [ids...]} con IDs de pacientes en espera.",
        f"  Ejemplo: {r['action_format']['example']}",
        "",
        "## Consejos",
        *[f"  - {s}" for s in r["strategy_hints"]],
    ]
    return "\n".join(lines)
