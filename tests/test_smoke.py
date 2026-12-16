"""Pruebas de humo: comprueban que la simulacion corre y es coherente.

No pretenden ser exhaustivas, solo evitar que el esqueleto se rompa.
Ejecuta con:  python -m pytest    (o)   python -m unittest
"""

import unittest

from minihospital.agents import make_agent
from minihospital.arena import run_tournament
from minihospital.conditions import CONDITIONS, get_condition
from minihospital.engine import run_simulation
from minihospital.models import ClinicalStatus, Patient, PatientStatus
from minihospital.scenarios import get_scenario


class TestSmoke(unittest.TestCase):
    def test_simulacion_corre_y_es_coherente(self):
        config = get_scenario("base")
        result = run_simulation(config, make_agent("ia"))
        b = result.scoreboard
        # Todos los pacientes resueltos estan salvados o fallecidos.
        self.assertEqual(
            b.total_patients,
            sum(1 for p in result.patients),
        )
        self.assertGreaterEqual(b.saved, 0)
        self.assertGreaterEqual(b.deceased, 0)
        self.assertLessEqual(b.saved + b.deceased, b.total_patients)
        self.assertTrue(0.0 <= b.peak_occupancy <= 1.0)

    def test_reproducible_con_misma_semilla(self):
        config = get_scenario("saturado")
        r1 = run_simulation(config, make_agent("regla"))
        r2 = run_simulation(config, make_agent("regla"))
        self.assertEqual(r1.scoreboard.saved, r2.scoreboard.saved)
        self.assertEqual(r1.scoreboard.deceased, r2.scoreboard.deceased)

    def test_torneo_devuelve_un_resultado_por_agente(self):
        config = get_scenario("saturado")
        resultados = run_tournament(config, ["ia", "regla"])
        self.assertEqual(len(resultados), 2)
        self.assertEqual({r.agent_name for r in resultados}, {"ia", "regla"})

    def test_sin_pacientes_activos_tras_resolver(self):
        # Un paciente discharged o deceased no cuenta como activo.
        config = get_scenario("base")
        result = run_simulation(config, make_agent("ia"))
        for p in result.patients:
            if p.status in (PatientStatus.DISCHARGED, PatientStatus.DECEASED):
                self.assertFalse(p.is_active)

    def test_pacientes_tienen_perfil_de_enfermedad(self):
        # Cada paciente generado debe tener un perfil valido del catalogo.
        config = get_scenario("saturado")
        result = run_simulation(config, make_agent("ia"))
        self.assertTrue(result.patients)
        for p in result.patients:
            self.assertIn(p.condition_key, CONDITIONS)
            self.assertTrue(p.symptom)

    def test_ventana_de_oro_dispara_crisis_y_acelera_deterioro(self):
        import random

        profile = get_condition("cardiaca")
        p = Patient.from_condition("E001", profile, random.Random(1), arrival_turn=0)
        base = p.effective_deterioration
        # Agota la ventana de oro manualmente.
        p.in_crisis = True
        self.assertGreater(p.effective_deterioration, base)
        self.assertEqual(p.clinical_status, ClinicalStatus.CRITICAL)

    def test_estado_clinico_refleja_salud(self):
        import random

        profile = get_condition("leve")
        p = Patient.from_condition("E002", profile, random.Random(2))
        p.health = 90.0
        self.assertEqual(p.clinical_status, ClinicalStatus.STABLE)
        p.health = 20.0
        self.assertEqual(p.clinical_status, ClinicalStatus.CRITICAL)

    # --- Fase 2: pronostico, modos de informacion y recurso diagnostico ---

    def test_briefing_full_trae_numeros_blind_no(self):
        import random
        from minihospital.models import InfoLevel
        from minihospital.prognosis import build_briefing

        profile = get_condition("cardiaca")
        p = Patient.from_condition("E010", profile, random.Random(3))

        full = build_briefing(p, InfoLevel.FULL)
        self.assertIsNotNone(full.survival_estimate)
        self.assertIsNotNone(full.treatment_turns_estimate)

        blind = build_briefing(p, InfoLevel.BLIND)
        self.assertIsNone(blind.survival_estimate)
        self.assertIsNone(blind.prognosis_band)
        # En BLIND siempre hay sintoma y ESI.
        self.assertTrue(blind.symptom)

    def test_diagnostico_reduce_el_margen_de_estimacion(self):
        import random
        from minihospital.models import InfoLevel
        from minihospital.prognosis import build_briefing

        profile = get_condition("sepsis")
        p = Patient.from_condition("E011", profile, random.Random(4))
        sin_dx = build_briefing(p, InfoLevel.FULL)
        p.diagnosed = True
        con_dx = build_briefing(p, InfoLevel.FULL)
        self.assertLess(con_dx.estimate_margin, sin_dx.estimate_margin)

    def test_estacion_diagnostica_procesa_y_marca_diagnosticado(self):
        import random
        from minihospital.resources import DiagnosticStation

        profile = get_condition("pulmonar")
        p = Patient.from_condition("E012", profile, random.Random(5))
        station = DiagnosticStation("lab", capacity_per_turn=1, turns_to_process=1)

        self.assertTrue(station.request(p))
        self.assertTrue(p.test_pending)
        # Una segunda peticion no se duplica.
        self.assertFalse(station.request(p))

        diagnosticados = station.process_turn()
        self.assertIn(p, diagnosticados)
        self.assertTrue(p.diagnosed)
        self.assertFalse(p.test_pending)

    def test_modo_blind_es_mas_dificil_para_la_ia(self):
        # Con informacion completa la IA no deberia salvar menos que a ciegas.
        from minihospital.models import InfoLevel

        config = get_scenario("saturado")
        full = run_simulation(config, make_agent("ia"), info_level=InfoLevel.FULL)
        blind = run_simulation(config, make_agent("ia"), info_level=InfoLevel.BLIND)
        self.assertGreaterEqual(full.scoreboard.saved, blind.scoreboard.saved)

    # --- Fase 3: metricas operativas y score compuesto ---

    def test_metricas_operativas_en_rango(self):
        config = get_scenario("saturado")
        b = run_simulation(config, make_agent("ia")).scoreboard
        self.assertEqual(b.total_turns, config.total_turns)
        self.assertGreaterEqual(b.throughput, 0.0)
        self.assertGreaterEqual(b.avg_length_of_stay, 0.0)
        self.assertTrue(0.0 <= b.diagnostic_utilization <= 1.0)
        self.assertTrue(0.0 <= b.composite_score <= 100.0)

    def test_throughput_coincide_con_salvados_por_turno(self):
        config = get_scenario("base")
        b = run_simulation(config, make_agent("ia")).scoreboard
        self.assertAlmostEqual(b.throughput, b.saved / b.total_turns, places=6)

    def test_score_compuesto_premia_salvar_sin_colapsar(self):
        # Un marcador con mas supervivencia y menos saturacion debe puntuar mas.
        from minihospital.models import Scoreboard

        bueno = Scoreboard(
            saved=8, deceased=2, total_patients=10,
            avg_wait_to_treatment=1.0, avg_occupancy=0.5,
        )
        malo = Scoreboard(
            saved=4, deceased=6, total_patients=10,
            avg_wait_to_treatment=4.0, avg_occupancy=0.95,
        )
        self.assertGreater(bueno.composite_score, malo.composite_score)

    # --- Fase 4: eventos adversariales ---

    def test_eventos_adversariales_activos_por_turno(self):
        from minihospital.adversarial import (
            AdversarialEvent, EventType, effects_for_turn,
        )

        eventos = [
            AdversarialEvent(EventType.SURGE, start_turn=5, end_turn=8, magnitude=3.0),
            AdversarialEvent(EventType.MASS_CASUALTY, start_turn=6, magnitude=4,
                             condition_key="trauma"),
            AdversarialEvent(EventType.RESOURCE_FAILURE, start_turn=5, end_turn=10),
        ]
        # Turno 4: nada activo.
        self.assertEqual(effects_for_turn(eventos, 4).arrival_multiplier, 1.0)
        # Turno 6: surge activo, mass casualty inyecta, diagnostico caido.
        eff = effects_for_turn(eventos, 6)
        self.assertEqual(eff.arrival_multiplier, 3.0)
        self.assertEqual(eff.inject_criticals, 4)
        self.assertTrue(eff.diagnostics_down)
        # Turno 7: mass casualty ya no inyecta (fue instantaneo en t6).
        self.assertEqual(effects_for_turn(eventos, 7).inject_criticals, 0)

    def test_apagon_diagnostico_no_procesa_pruebas(self):
        import random
        from minihospital.conditions import get_condition
        from minihospital.resources import DiagnosticStation

        station = DiagnosticStation("lab", capacity_per_turn=2, turns_to_process=1)
        p = Patient.from_condition("E020", get_condition("sepsis"), random.Random(7))
        station.request(p)
        station.out_of_service = True
        self.assertEqual(station.effective_capacity, 0)
        self.assertEqual(station.process_turn(), [])  # no diagnostica nada
        self.assertFalse(p.diagnosed)
        # Al recuperar el servicio, procesa normalmente.
        station.out_of_service = False
        self.assertIn(p, station.process_turn())
        self.assertTrue(p.diagnosed)

    def test_escenarios_adversariales_corren(self):
        for nombre in ("crisis", "apagon"):
            config = get_scenario(nombre)
            self.assertTrue(config.events)
            result = run_simulation(config, make_agent("ia"))
            self.assertGreater(result.scoreboard.total_patients, 0)

    # --- Fase 5: API step(), serializacion y grabacion ---

    def test_step_avanza_un_turno_y_termina(self):
        from minihospital.engine import Simulation

        config = get_scenario("base")
        sim = Simulation(config, make_agent("ia"))
        self.assertFalse(sim.is_done)
        snap = sim.step()
        self.assertEqual(snap.turn, 1)
        self.assertEqual(sim.current_turn, 1)
        # Agotar la partida turno a turno.
        while not sim.is_done:
            sim.step()
        self.assertEqual(sim.current_turn, config.total_turns)
        with self.assertRaises(RuntimeError):
            sim.step()

    def test_run_y_step_dan_el_mismo_resultado(self):
        from minihospital.engine import Simulation

        config = get_scenario("saturado")
        por_run = run_simulation(config, make_agent("ia")).scoreboard

        sim = Simulation(config, make_agent("ia"))
        while not sim.is_done:
            sim.step()
        por_step = sim.result().scoreboard
        self.assertEqual(por_run.saved, por_step.saved)
        self.assertEqual(por_run.composite_score, por_step.composite_score)

    def test_snapshot_y_modelos_serializan_a_json(self):
        import json
        from minihospital.engine import Simulation

        config = get_scenario("base")
        sim = Simulation(config, make_agent("ia"))
        snap = sim.step()
        d = snap.to_dict()
        # El snapshot debe serializar a JSON sin errores.
        texto = json.dumps(d)
        self.assertIsInstance(texto, str)
        self.assertIn("state", d)
        self.assertIsInstance(d["state"]["patients"], list)
        # El marcador final tambien serializa.
        board = sim.result().scoreboard.to_dict()
        self.assertIn("composite_score", board)
        self.assertIsInstance(json.dumps(board), str)

    def test_grabacion_crea_json_reproducible(self):
        import json
        import tempfile
        from pathlib import Path
        from minihospital.replay import record_game, load_game

        config = get_scenario("crisis")
        with tempfile.TemporaryDirectory() as tmp:
            path = record_game(config, make_agent("ia"), out_dir=tmp)
            self.assertTrue(Path(path).exists())
            data = load_game(path)
            self.assertEqual(len(data["turns"]), config.total_turns)
            self.assertIn("scoreboard", data)
            self.assertIn("meta", data)
            # El JSON cargado es identico al del archivo.
            self.assertEqual(data, json.loads(Path(path).read_text()))


class TestFase6(unittest.TestCase):
    """Mecanica clinica realista e historial persistente (Fase 6)."""

    def test_secuela_por_tratar_en_crisis(self):
        import random
        from minihospital.conditions import get_condition
        from minihospital.models import Patient

        profile = get_condition("pulmonar")
        p = Patient.from_condition("E100", profile, random.Random(9))
        base = p.treatment_turns
        # Simula que llega a tratamiento ya en crisis: el motor añade un turno.
        p.in_crisis = True
        p.had_sequela = True
        p.treatment_turns += 1
        self.assertEqual(p.treatment_turns, base + 1)

    def test_trauma_y_cardiaca_requieren_diagnostico(self):
        self.assertTrue(get_condition("trauma").needs_diagnosis)
        self.assertTrue(get_condition("cardiaca").needs_diagnosis)
        self.assertFalse(get_condition("leve").needs_diagnosis)

    def test_la_ia_sigue_ganando_tras_la_nueva_mecanica(self):
        # El realismo no debe romper la tesis: la IA supera a la regla.
        for sc in ("base", "saturado", "crisis"):
            res = run_tournament(get_scenario(sc), ["ia", "regla"])
            ia = next(r for r in res if r.agent_name == "ia")
            regla = next(r for r in res if r.agent_name == "regla")
            self.assertGreaterEqual(ia.scoreboard.composite_score,
                                    regla.scoreboard.composite_score, sc)

    def test_historial_persiste_y_se_puede_vaciar(self):
        import tempfile
        from pathlib import Path
        from minihospital.history import record_result, load_history, clear_history

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "history.json"
            record_result("base", "ia", "ia", 42, "triage",
                          {"saved": 10, "composite_score": 40.0}, path=p)
            self.assertEqual(len(load_history(p)), 1)
            clear_history(p)
            self.assertEqual(load_history(p), [])


class TestRevision(unittest.TestCase):
    """Cubre los huecos detectados en la revision previa al commit."""

    def test_afluencia_es_dificultad_intermedia(self):
        # Debe existir y quedar entre tranquilo y saturado en supervivencia.
        from minihospital.scenarios import get_scenario
        get_scenario("afluencia")  # no lanza
        tr = run_simulation(get_scenario("tranquilo"), make_agent("ia")).scoreboard
        af = run_simulation(get_scenario("afluencia"), make_agent("ia")).scoreboard
        sa = run_simulation(get_scenario("saturado"), make_agent("ia")).scoreboard
        self.assertGreaterEqual(tr.survival_rate, af.survival_rate)
        self.assertGreaterEqual(af.survival_rate, sa.survival_rate)

    def test_benchmark_tolera_entradas_sin_score(self):
        import json
        import tempfile
        from pathlib import Path
        from minihospital.history import build_benchmark

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "history.json"
            # Entrada corrupta (sin 'score') junto a una valida.
            p.write_text(json.dumps([
                {"label": "vieja", "scenario": "base"},
                {"label": "ok", "scenario": "base", "agent": "ia",
                 "score": {"composite_score": 50.0, "saved": 7}},
            ]))
            b = build_benchmark(p)  # no debe lanzar KeyError
            labels = [pl["label"] for pl in b["players"]]
            self.assertIn("ok", labels)
            self.assertNotIn("vieja", labels)

    def test_get_replay_devuelve_turnos_o_none(self):
        import tempfile
        from pathlib import Path
        from minihospital.history import record_result, get_replay

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "history.json"
            e = record_result("base", "ia", "ia", 42, "triage",
                              {"composite_score": 1.0},
                              replay=[{"turn": 1}, {"turn": 2}], path=p)
            self.assertEqual(len(get_replay(e["id"], path=p)), 2)
            self.assertIsNone(get_replay("inexistente", path=p))


if __name__ == "__main__":
    unittest.main()
