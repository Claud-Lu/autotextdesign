import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(monkeypatch):
    for key in ('HEALTHGUARD_ENABLED', 'HEALTHGUARD_APP_KEY', 'OPS_ANALYTICS_ENABLED',
                'OPS_ANALYTICS_SCRIPT_URL', 'OPS_ANALYTICS_ENDPOINT', 'OPS_ANALYTICS_PROJECT'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HEALTHGUARD_SITE_ORIGIN", "https://site.example.test")
    monkeypatch.setenv("HEALTHGUARD_COLLECTOR_PORT", "9999")
    return TestClient(app)


def test_default_has_no_telemetry_scripts_or_external_csp(client):
    for path in ('/', '/index.html'):
        response = client.get(path)
        assert 'ops.chathappy.cn' not in response.text
        assert 'healthguard-web-0.4.0.js' not in response.text
        assert '/api/monitoring-config.js' not in response.text
        assert '未启用错误监控或访问统计' in response.text
        assert 'ops.chathappy.cn' not in response.headers['content-security-policy']
        assert 'no-store' in response.headers['cache-control']
    config = client.get('/api/monitoring-config.js')
    assert '"enabled": false' in config.text
    assert config.headers['cache-control'] == 'no-store'


def test_project_key_alone_does_not_enable_monitoring(client, monkeypatch):
    monkeypatch.setenv('HEALTHGUARD_APP_KEY', 'web_test_project')
    response = client.get('/api/monitoring-config.js')
    assert '"enabled": false' in response.text
    assert 'web_test_project' not in response.text
    assert 'healthguard-web-0.4.0.js' not in client.get('/').text


def test_monitoring_requires_explicit_switch_and_exposes_only_public_config(client, monkeypatch):
    monkeypatch.setenv('HEALTHGUARD_ENABLED', 'true')
    monkeypatch.setenv('HEALTHGUARD_APP_KEY', 'web_test_project')
    monkeypatch.setenv('HEALTHGUARD_ADMIN_PASSWORD', 'never-expose-admin-password')
    response = client.get('/api/monitoring-config.js')
    assert '"enabled": true' in response.text
    assert 'web_test_project' not in response.text
    assert 'appKey' not in response.text
    assert 'never-expose-admin-password' not in response.text
    html = client.get('/').text
    assert html.index('healthguard-web-0.4.0.js') < html.index('async function init()')
    assert '已启用错误监控' in html
    assert '未启用访问统计' in html
    assert 'ops.chathappy.cn' not in html


def test_analytics_is_independent_and_deployment_configured(client, monkeypatch):
    monkeypatch.setenv('OPS_ANALYTICS_ENABLED', 'true')
    monkeypatch.setenv('OPS_ANALYTICS_PROJECT', 'sample-project')
    monkeypatch.setenv('OPS_ANALYTICS_SCRIPT_URL', 'https://analytics.example.test/sdk.js')
    monkeypatch.setenv('OPS_ANALYTICS_ENDPOINT', 'https://events.example.test/api/events')
    response = client.get('/')
    assert 'data-project="sample-project"' in response.text
    assert 'data-endpoint="https://events.example.test/api/events"' in response.text
    assert '已启用访问统计' in response.text
    assert 'healthguard-web-0.4.0.js' not in response.text
    assert 'https://analytics.example.test' in response.headers['content-security-policy']
    assert 'https://events.example.test' in response.headers['content-security-policy']
    monkeypatch.setenv('OPS_ANALYTICS_ENABLED', 'false')
    disabled = client.get('/')
    assert 'analytics.example.test' not in disabled.text
    assert 'analytics.example.test' not in disabled.headers['content-security-policy']


@pytest.mark.parametrize('url', ['javascript:alert(1)', 'https://user:pass@example.test/a',
                                'https://example.test/\" onload=\"x', '//example.test/sdk.js',
                                'https://example.test/;x\nscript-src *'])
def test_invalid_analytics_configuration_fails_closed(client, monkeypatch, url):
    monkeypatch.setenv('OPS_ANALYTICS_ENABLED', 'true')
    monkeypatch.setenv('OPS_ANALYTICS_PROJECT', 'sample')
    monkeypatch.setenv('OPS_ANALYTICS_SCRIPT_URL', url)
    monkeypatch.setenv('OPS_ANALYTICS_ENDPOINT', 'https://events.example.test/api/events')
    response = client.get('/')
    assert 'data-project="sample"' not in response.text
    assert '未启用错误监控或访问统计' in response.text


def test_no_blanket_no_data_claim(client):
    html = client.get('/').text
    assert '服务器不保存任何数据' not in html
    assert '服务器不保存数据' not in html
    assert '不保存上传图片、项目文件或生成的字体' in html
    assert '基础访问日志' in html
