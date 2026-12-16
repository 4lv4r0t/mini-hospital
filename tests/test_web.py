import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from minihospital.agents import Decision, make_agent
from minihospital.engine import Simulation
from minihospital.scenarios import get_scenario
from minihospital.web_server import Handler


class TestWebIntegration(unittest.TestCase):
    def test_prepare_decide_and_invalid_decision(self):
        sim = Simulation(get_scenario('base'), make_agent('regla'))
        state, briefings, free, slots = sim.prepare_turn()
        self.assertIs(state, sim.prepare_turn()[0])
        self.assertEqual(sim.current_turn, 0)
        with self.assertRaises(ValueError):
            sim.finish_turn(Decision(admit=state.waiting * (free + 1)))
        self.assertEqual(sim.current_turn, 0)
        sim.finish_turn(sim.agent.decide(state, briefings, free, slots))
        self.assertEqual(sim.current_turn, 1)

    def test_http_game_completes(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        root = f'http://127.0.0.1:{server.server_port}'
        def post(path, data):
            req = Request(root + path, data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
            with urlopen(req) as response:
                return json.load(response)
        # Aislar el historial en un archivo temporal (no tocar runs/ real).
        tmpdir = tempfile.TemporaryDirectory()
        hist = Path(tmpdir.name) / 'history.json'
        import minihospital.web_server as ws
        orig_rec, orig_load, orig_bench = ws.record_result, ws.load_history, ws.build_benchmark
        ws.record_result = lambda *a, **k: orig_rec(*a, **{**k, 'path': hist})
        ws.load_history = lambda *a, **k: orig_load(hist)
        ws.build_benchmark = lambda *a, **k: orig_bench(hist)
        try:
            with urlopen(root + '/') as response:
                self.assertIn(b'MiniHospital', response.read())
            # Un agente externo juega en modo humano, etiquetando su nombre.
            run = post('/api/start', {'scenario': 'base', 'agent': 'humano',
                                      'seed': 42, 'label': 'test-agent'})
            session = run['session']
            for _ in range(30):
                view = run['view']
                admit = view['state']['waiting_ids'][:view['free']]
                run = post('/api/step', {'session': session, 'admit': admit, 'tests': []})
            self.assertTrue(run['done'])
            self.assertEqual(run['score']['total_turns'], 30)
            # La partida queda registrada en el historial/benchmark.
            with urlopen(root + '/api/benchmark') as response:
                bench = json.load(response)
            self.assertIn('test-agent', [p['label'] for p in bench['players']])
        finally:
            ws.record_result, ws.load_history, ws.build_benchmark = orig_rec, orig_load, orig_bench
            tmpdir.cleanup()
            server.shutdown()
            server.server_close()
            thread.join()

if __name__ == '__main__':
    unittest.main()
