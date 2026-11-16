import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_monitoring_disabled_without_deployment_config(client, monkeypatch):
    monkeypatch.delenv('HEALTHGUARD_APP_KEY', raising=False)
    response = client.get('/api/monitoring-config.js')
    assert response.status_code == 200
    assert '"enabled": false' in response.text
    assert response.headers['cache-control'] == 'no-store'


def test_monitoring_exposes_only_public_project_config(client, monkeypatch):
    monkeypatch.setenv('HEALTHGUARD_APP_KEY', 'web_test_project')
    monkeypatch.setenv('HEALTHGUARD_ADMIN_PASSWORD', 'never-expose-admin-password')
    monkeypatch.setenv('HEALTHGUARD_RELEASE', '1.3.1-test')
    response = client.get('/api/monitoring-config.js')
    assert '"enabled": true' in response.text
    assert 'web_test_project' in response.text
    assert '1.3.1-test' in response.text
    assert 'never-expose-admin-password' not in response.text
    assert '"endpoint": "/api/healthguard/events/batch"' in response.text


def test_monitoring_is_self_hosted_and_loaded_before_app(client):
    html = client.get('/').text
    assert html.index('/api/monitoring-config.js') < html.index('async function init()')
    assert 'healthguard-web-0.4.0.js' in html
    assert 'monitoring-v1.js' in html
    bundle = client.get('/vendor/healthguard-web-0.4.0.js')
    assert bundle.status_code == 200
    assert '0.4.0' in bundle.text
