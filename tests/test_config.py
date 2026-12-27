import json
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_grafana_dashboard_is_well_formed():
    dashboard = json.loads((ROOT / 'observability/grafana/dashboards/aiops-overview.json').read_text())
    assert len(dashboard['panels']) >= 4
    assert len({p['id'] for p in dashboard['panels']}) == len(dashboard['panels'])


def test_compose_binds_ports_to_localhost():
    compose = yaml.safe_load((ROOT / 'compose.yaml').read_text())
    assert compose['services']['aiops-api']['ports'][0].startswith('127.0.0.1:')
    assert compose['services']['grafana']['ports'][0].startswith('127.0.0.1:')
    assert all(not service.get('privileged', False) for service in compose['services'].values())
