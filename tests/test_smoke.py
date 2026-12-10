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


if __name__ == "__main__":
    unittest.main()
