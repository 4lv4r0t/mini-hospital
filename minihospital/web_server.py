"""Servidor local para jugar desde el navegador, sin dependencias externas."""
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse, parse_qs
import json
import secrets

from .agents import Decision, make_agent
from .engine import Simulation
from .history import build_benchmark, clear_history, get_replay, load_history, record_result
from .models import InfoLevel
from .rules_api import build_rules, rules_as_text
from .scenarios import SCENARIOS, get_scenario

ROOT = Path(__file__).parent / 'web'
SESSIONS = {}
MAX_SESSIONS = 50  # tope de guardias en memoria; descarta las mas antiguas
LOCK = Lock()


def view(sim):
    state, briefings, free, slots = sim.prepare_turn()
    return {'state': state.to_dict(), 'briefings': {k: b.to_dict() for k, b in briefings.items()},
            'free': free, 'test_slots': slots, 'events': list(sim._last_effects.active_labels),
            'score': sim.result().scoreboard.to_dict()}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, kind='application/json; charset=utf-8'):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8') if isinstance(data, (dict, list)) else data
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _bad_origin(self):
        """True si la peticion viene de un Origin distinto (proteccion CSRF).

        Se aplica a los endpoints de API. Como el servidor escucha solo en
        127.0.0.1, esto evita que otra pagina abierta en el navegador lea/escriba.
        """
        origin = self.headers.get('Origin')
        host = self.headers.get('Host')
        return bool(origin) and origin != 'http://' + host

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith('/api/') and self._bad_origin():
            return self.reply(403, {'error': 'Origen no permitido'})
        if path == '/api/scenarios':
            return self.reply(200, [{'name': n, 'beds': c.total_beds, 'doctors': c.total_doctors,
                                      'turns': c.total_turns, 'arrivals': c.arrivals_per_turn,
                                      'seed': c.seed, 'events': [e.label for e in c.events]} for n, c in SCENARIOS.items()])
        if path == '/api/rules':
            return self.reply(200, build_rules())
        if path == '/api/rules.txt':
            return self.reply(200, rules_as_text().encode('utf-8'), 'text/plain; charset=utf-8')
        if path == '/api/history':
            # Lista ligera: sin los replays (que pueden ser grandes).
            return self.reply(200, [{k: v for k, v in e.items() if k != 'replay'}
                                     for e in load_history()])
        if path == '/api/benchmark':
            return self.reply(200, build_benchmark())
        if path == '/api/replay':
            qs = parse_qs(urlparse(self.path).query)
            rid = (qs.get('id') or [''])[0]
            rep = get_replay(rid)
            if rep is None:
                return self.reply(404, {'error': 'Sin replay para esa partida'})
            return self.reply(200, {'turns': rep})
        files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/style.css': ('style.css', 'text/css; charset=utf-8'), '/agent.html': ('agent.html', 'text/html; charset=utf-8'),
                 '/anime.min.js': ('anime.min.js', 'text/javascript; charset=utf-8')}
        if path not in files:
            return self.reply(404, {'error': 'No encontrado'})
        name, kind = files[path]
        return self.reply(200, (ROOT / name).read_bytes(), kind)

    def do_POST(self):
        if self._bad_origin():
            return self.reply(403, {'error': 'Origen no permitido'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length > 16384:
                raise ValueError('Solicitud demasiado grande')
            data = json.loads(self.rfile.read(length) or b'{}')
            with LOCK:
                if self.path == '/api/start':
                    cfg = get_scenario(data.get('scenario', 'base'))
                    seed = int(data.get('seed', 42))
                    cfg = replace(cfg, seed=seed)
                    agent_name = data.get('agent', 'regla')
                    if agent_name not in ('ia', 'regla', 'humano'):
                        raise ValueError('Agente no valido')
                    label = str(data.get('label', '') or '')[:40]
                    sim = Simulation(cfg, make_agent('regla' if agent_name == 'humano' else agent_name), info_level=InfoLevel.TRIAGE)
                    session = secrets.token_urlsafe(18)
                    # Evita fuga de memoria: descarta la guardia mas antigua si se
                    # acumulan partidas abandonadas (pestana cerrada a mitad, etc.).
                    while len(SESSIONS) >= MAX_SESSIONS:
                        SESSIONS.pop(next(iter(SESSIONS)))
                    SESSIONS[session] = [sim, agent_name, label, seed, []]
                    return self.reply(200, {'session': session, 'view': view(sim)})
                if self.path == '/api/history/clear':
                    clear_history()
                    return self.reply(200, {'ok': True})
                if self.path != '/api/step':
                    return self.reply(404, {'error': 'No encontrado'})
                sim, agent_name, label, seed, turns = SESSIONS[data['session']]
                state, briefs, free, slots = sim.prepare_turn()
                if agent_name == 'humano':
                    patients = {p.id: p for p in state.waiting}
                    admit_ids, test_ids = data.get('admit', []), data.get('tests', [])
                    if not isinstance(admit_ids, list) or not isinstance(test_ids, list):
                        raise ValueError('Seleccion invalida')
                    if any(not isinstance(i, str) or i not in patients for i in admit_ids + test_ids):
                        raise ValueError('Paciente no disponible')
                    decision = Decision([patients[i] for i in admit_ids], [patients[i] for i in test_ids])
                else:
                    decision = sim.agent.decide(state, briefs, free, slots)
                snapshot = sim.finish_turn(decision).to_dict()
                turns.append(snapshot)
                score = sim.result().scoreboard.to_dict()
                response = {'snapshot': snapshot, 'score': score, 'done': sim.is_done}
                if sim.is_done:
                    # Registrar en el historial persistente con el replay completo.
                    record_result(sim.config.name, agent_name, label, seed,
                                  sim.info_level.value, score, replay=turns)
                    del SESSIONS[data['session']]
                else:
                    response['view'] = view(sim)
                return self.reply(200, response)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            return self.reply(400, {'error': str(exc) or 'Solicitud invalida'})


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='Servidor local de MiniHospital')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'MiniHospital disponible en http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
