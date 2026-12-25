"""Single WSGI deployment entrypoint; existing API modules are imported, not built separately."""
import importlib.util
import hmac
import os
import sys
from functools import lru_cache
from pathlib import Path
from flask import Flask, Response, jsonify, request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
app = Flask(__name__)
MODULES = {
    '/api/forecasts': 'forecasts',
    '/api/quality': 'quality',
    '/api/prediction-quality': 'quality',
    '/api/validation-health': 'validation-health',
    '/api/matching-diagnostics': 'matching-diagnostics',
    '/api/model-shadow-comparison': 'model-shadow-comparison',
    '/api/market-value': 'market-value',
    '/api/combo-recommendations': 'combo-recommendations',
    '/api/performance': 'performance',
    '/api/clv-analytics': 'clv-analytics',
    '/api/market-movement': 'market-movement',
    '/api/monte-carlo': 'monte-carlo',
    '/api/strategies': 'strategies',
    '/api/strategy-lab': 'strategy-lab',
    '/api/strategy-screener': 'strategy-screener',
    '/api/paper-bot': 'paper-bot',
    '/api/paper-bot/simulate': 'paper-bot',
    '/api/paper-bot-loop': 'paper-bot-loop',
    '/api/paper-bot/activity': 'paper-bot-activity',
    '/api/paper-bot/analytics': 'paper-bot-analytics',
    '/api/data-maturity': 'data-maturity',
    '/api/sync-odds': 'sync-odds',
    '/api/sync-fixtures': 'sync-fixtures',
    '/api/sync-scores': 'sync-scores',
    '/api/capture-closing-odds': 'capture-closing-odds',
    '/api/generate-forecasts': 'generate-forecasts',
    '/api/collect-the-odds-api-pinnacle': 'collect-the-odds-api-pinnacle',
}

@lru_cache(maxsize=None)
def load_app(name):
    module_name = 'football_api_' + name.replace('-', '_')
    spec = importlib.util.spec_from_file_location(module_name, ROOT / 'api' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    if name == 'paper-bot-loop':
        from src.paper_settlement import install_settlement
        install_settlement(module.app, module.sb, module.authorized)
    return module.app

@app.after_request
def no_store(response):
    response.headers['Cache-Control'] = 'no-store'
    return response

def train_new_leagues_authorized():
    sync_secret = os.environ.get('SYNC_SECRET', '')
    cron_secret = os.environ.get('CRON_SECRET', '')
    supplied = request.headers.get('x-sync-secret', '').encode('utf-8')
    bearer = request.headers.get('Authorization', '').encode('utf-8')
    if sync_secret and hmac.compare_digest(supplied, sync_secret.encode('utf-8')):
        return True
    return bool(cron_secret) and hmac.compare_digest(bearer, ('Bearer ' + cron_secret).encode('utf-8'))

@app.before_request
def dispatch():
    path = request.path.rstrip('/')
    if path == '/api/train-new-leagues' and not train_new_leagues_authorized():
        return jsonify(ok=False, error='unauthorized'), 403
    if path == '/api/check-alerts':
        return jsonify(ok=True, status='alerts_disabled', alerts=[], reason='prospective_calibration_not_validated', guardrails={'bets':'disabled','accumulators':'disabled','notifications':'disabled','recommendations':'disabled'})
    if path == '/api/bets' and request.method != 'GET':
        return jsonify(ok=False, error='bets_disabled_pending_validation'), 403
    if path.startswith('/api/bets/') and request.method != 'GET':
        return jsonify(ok=False, error='bets_disabled_pending_validation'), 403
    if path == '/api/health':
        return jsonify(ok=True, entrypoint='single_python_gateway', alerts='disabled')
    if not path.startswith('/api/'):
        return jsonify(ok=False, error='not_found'), 404
    name = MODULES.get(path, 'index')
    environ = request.environ.copy()
    if path == '/api/prediction-quality':
        environ['PATH_INFO'] = '/api/quality'
    return Response.from_app(load_app(name), environ)
