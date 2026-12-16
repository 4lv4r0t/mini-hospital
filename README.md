# MiniHospital

Simulador educativo de urgencias por turnos. Gestionas camas, médicos y una
estación de diagnóstico mientras llegan pacientes con distintas enfermedades, se
deterioran si esperan de más y pueden salvarse si los atiendes a tiempo. Un agente
automático, una persona o una IA externa toman las decisiones de triaje, y un
marcador mide cuántos pacientes se salvan sin colapsar el servicio.

Está inspirado en el *Clinical Environment Simulator* (Luo et al., *Nature
Medicine*, 2026): evaluar no solo si una IA responde bien a un caso aislado, sino
si **decide bien** cuando todo pasa a la vez y los recursos son escasos.

Requiere **Python 3.10 o superior** y **no necesita dependencias externas** (la
animación del front usa anime.js, incluido en el repositorio).

## Interfaz web

Desde la raíz del proyecto:

```bash
python -m minihospital.cli web
```

Abre **http://127.0.0.1:8000**. Para otro puerto: `python -m minihospital.cli web --port 8080`. Se detiene con Ctrl+C.

La web tiene tres pestañas:

- **Hospital**: una escena animada del servicio de urgencias. Las personas llegan
  a la sala de espera (coloreadas por enfermedad), pasan a un box cuando se les
  ingresa y salen al alta o fallecen. Incluye panel de recursos, bitácora que
  narra lo que ocurre cada turno y un marcador en vivo.
- **Historial**: todas las partidas registradas, con filtro por escenario, detalle
  por partida y un botón para **reproducir** la guardia turno a turno.
- **Benchmark**: comparativa agregada por jugador (puntaje medio, salvados,
  supervivencia…) para enfrentar distintos agentes.

Modos de juego (selector de la barra lateral):

- **Regla · gestión automática**: el agente decide solo. Puedes activar **Auto**
  para que los turnos avancen a la velocidad elegida.
- **Humano · toma el control**: en cada turno marcas a quién ingresar y a quién
  hacer pruebas antes de avanzar.

La **etiqueta del jugador** identifica la partida en el historial/benchmark (por
ejemplo tu nombre, o el modelo de una IA externa).

## Jugar como agente de IA externo

La página **Modo agente** (enlace en la cabecera, o `http://127.0.0.1:8000/agent.html`)
explica cómo otra IA —otra sesión de un asistente— puede leer las reglas e
interactuar con el simulador por HTTP, tomando decisiones de triaje como si fuera
una evaluación clínica real. Las reglas están en `GET /api/rules.txt` (texto) y
`GET /api/rules` (JSON).

## Terminal

```bash
python -m minihospital.cli scenarios                                   # escenarios y eventos
python -m minihospital.cli conditions                                  # perfiles de enfermedad
python -m minihospital.cli play --scenario crisis --agent humano --seed 42
python -m minihospital.cli tournament --scenario saturado --agents ia regla --seed 42
python -m minihospital.cli record --scenario base --agent ia --seed 42 # graba un replay a runs/
python -m unittest discover -s tests -v                                # pruebas
```

Agentes de terminal: `ia` (heurística con pronóstico), `regla` (triaje por ESI) y
`humano` (interactivo). La semilla hace cada partida reproducible.

## Escenarios

| Escenario   | Dificultad | Notas |
|-------------|------------|-------|
| `tranquilo` | Baja       | Pocas llegadas, mayoría leves |
| `base`      | Media-baja | Mezcla equilibrada |
| `afluencia` | Media      | Más ritmo y casos graves, sin eventos |
| `saturado`  | Alta       | Oleada sostenida de críticos |
| `crisis`    | Alta       | Pico de llegadas + accidente con múltiples traumas |
| `apagon`    | Alta       | Caída temporal de la estación de diagnóstico |

## Cómo funciona

- **Triaje ESI** (1 crítico … 5 leve) y estado clínico visible (estable /
  en observación / crítico).
- **Ventana de oro**: si un paciente grave espera de más, entra en crisis y su
  deterioro se acelera; tratarlo entonces deja secuela (tarda más).
- **Diagnóstico**: trauma y cardíaca se tratan mejor con una prueba previa; la
  estación procesa un número limitado de pruebas por turno.
- **Recursos**: las camas limitan cuántos pacientes están en tratamiento a la vez;
  los médicos, cuántos tratamientos avanzan por turno.
- **Puntaje compuesto** (0–100): 70% supervivencia + 30% salud operativa (penaliza
  saturación y esperas). Es una combinación educativa, no una medida clínica.

La partida termina al agotar los turnos; los pacientes que sigan en espera o
tratamiento quedan como pendientes.

## Estructura

```
minihospital/
  engine.py        motor por turnos
  models.py        tipos de dominio (Patient, HospitalState, Scoreboard…)
  conditions.py    perfiles de enfermedad
  agents.py        agentes de decisión (ia, regla, humano)
  prognosis.py     pronóstico por paciente (briefings)
  resources.py     estación de diagnóstico
  adversarial.py   eventos de crisis
  scenarios.py     configuración de partidas
  scoring.py       marcador y métricas
  arena.py         torneo entre agentes (terminal)
  history.py       historial y benchmark persistentes
  replay.py        grabación de partidas
  rules_api.py     reglas auto-descriptivas para agentes externos
  web_server.py    servidor HTTP local
  web/             interfaz web (index.html, app.js, style.css, agent.html)
tests/             pruebas
```
