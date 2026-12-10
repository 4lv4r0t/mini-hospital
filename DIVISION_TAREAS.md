# Reparto de trabajo

Dos personas. El proyecto se divide en dos roles con una **frontera clara**:
`minihospital/models.py`. Todo lo que cruza entre roles pasa por esos tipos
(`Patient`, `HospitalState`, `Scoreboard`), así ambos pueden avanzar en paralelo
sin pisarse.

La regla de oro del agente: recibe un `HospitalState` y devuelve **a qué
pacientes atender**. Nada más cruza la frontera.

---

## Rol A — Motor de simulación + IA de decisión (Álvaro)

Es el **núcleo** del proyecto y lo más vistoso para defender: aquí vive la idea
de "decidir bien, no solo responder bien".

Archivos: `engine.py`, `agents.py` (y co-propiedad de `models.py`).

Responsabilidades:
- Motor por turnos: llegadas, deterioro de pacientes, tratamiento con camas y
  médicos limitados, altas y fallecimientos.
- Las políticas de decisión que compiten:
  - `RuleAgent` — regla simple de referencia (el más grave primero).
  - `AIAgent` — la IA que pondera riesgo de muerte × rescatabilidad × coste de
    recursos, y se vuelve más utilitaria cuando el hospital se satura.
  - `HumanAgent` — deja decidir a una persona.
- Afinar y justificar el modelo de la IA (es lo que se expone en la defensa).

Tareas pendientes / ideas de ampliación:
- [ ] Añadir más señales a la IA (p. ej. penalizar dejar camas vacías).
- [ ] Permitir que un médico "libre" acelere tratamientos.
- [ ] Documentar por qué la IA gana (o no) frente a la regla en cada escenario.

## Rol B — Marcador, escenarios, arena y front (compañero)

Toda la experiencia alrededor del núcleo, culminando en el **front bonito**.

Archivos: `scenarios.py`, `scoring.py`, `arena.py`, `cli.py` (y co-propiedad de
`models.py`).

Responsabilidades:
- `scenarios.py`: definir escenarios (camas, médicos, oleadas de pacientes,
  semilla). Idea: cargarlos desde JSON para diseñar "niveles" sin tocar código.
- `scoring.py`: las métricas duales (salvados, fallecidos, espera media,
  saturación pico y media).
- `arena.py`: el modo torneo que enfrenta IA vs regla vs humano de forma justa.
- `cli.py`: la interfaz de terminal (modo de referencia).
- **Front bonito** (fase 2): una interfaz gráfica/web que consuma `HospitalState`
  y `Scoreboard` y anime el tablero de urgencias, turno a turno. Como el motor ya
  expone todo como datos puros, el front no necesita tocar la lógica.

Tareas pendientes / ideas de ampliación:
- [ ] Cargar escenarios desde archivos JSON.
- [ ] Añadir métrica de "tiempo hasta tratamiento" por nivel ESI.
- [ ] Prototipo del front (web o escritorio) sobre la API de `models.py`.
- [ ] Guardar el log de cada partida en `runs/` para reproducir y animar.

---

## Flujo de trabajo sugerido

1. `models.py` se acuerda entre los dos y se cambia poco: es el contrato.
2. Cada quien trabaja en su carpeta y abre *pull requests*.
3. El modo `tournament` sirve de prueba de integración: si IA, regla y humano
   corren sobre el mismo escenario y el marcador cuadra, ambas partes encajan.
