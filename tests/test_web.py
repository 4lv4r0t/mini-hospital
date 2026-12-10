import json
import threading
import unittest
from http.server import ThreadingHTTPServer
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

    def test_http_tournament_completes(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        root = f'http://127.0.0.1:{server.server_port}'
        def post(path, data):
            req = Request(root + path, data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
            with urlopen(req) as response:
                return json.load(response)
        try:
            with urlopen(root + '/') as response:
                self.assertIn(b'MiniHospital', response.read())
            run = post('/api/start', {'scenario': 'base', 'agent': 'torneo', 'seed': 42})
            session = run['session']
            for _ in range(30):
                view = run['view']
                admit = view['state']['waiting_ids'][:view['free']]
                run = post('/api/step', {'session': session, 'admit': admit, 'tests': []})
            self.assertTrue(run['done'])
            self.assertEqual({r['agent'] for r in run['comparison']}, {'ia', 'regla', 'humano'})
            self.assertEqual(run['score']['total_turns'], 30)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

if __name__ == '__main__':
    unittest.main()
