# MiniHospital

Simulador educativo de urgencias por turnos. Gestiona camas, médicos y pruebas diagnósticas ante llegadas de pacientes y eventos como oleadas o apagones. Requiere Python 3.10 o superior y no necesita dependencias externas.

## Interfaz web 2D

Desde esta carpeta ejecuta:

```powershell
python -m minihospital.cli web
```

Abre **http://127.0.0.1:8000** en el navegador. Para usar otro puerto: `python -m minihospital.cli web --port 8080`. Detén el servidor con Ctrl+C.

Elige el escenario y la semilla, y comienza la guardia. En los modos automáticos, avanza turno a turno para observar las decisiones. En modo humano, marca los pacientes que ingresarán y, opcionalmente, los que recibirán pruebas antes de avanzar. El número de médicos determina cuántos tratamientos progresan en cada turno. El torneo enfrenta tu guardia con IA y regla usando la misma semilla y el mismo nivel de información de triaje.

La partida termina al completar los turnos configurados; los pacientes que sigan en espera o tratamiento se muestran como pendientes. La espera media incluye únicamente pacientes que comenzaron tratamiento; la saturación mostrada durante la partida es la ocupación actual, y la comparación final utiliza la saturación media. El puntaje compuesto es una combinación educativa de resultados de pacientes y operación, no una medida clínica.

## Terminal

```powershell
python -m minihospital.cli scenarios
python -m minihospital.cli play --scenario crisis --agent humano --seed 42
python -m minihospital.cli tournament --scenario saturado --agents ia regla humano --mode triage --seed 42
python -m minihospital.cli record --scenario base --agent ia --seed 42
python -m unittest discover -s tests -v
```

Los escenarios incluyen `base`, `tranquilo`, `saturado`, `crisis` y `apagon`. El torneo en terminal solicita las decisiones humanas interactivamente cuando se incluye `humano`.
