from subprocess import CalledProcessError
from unittest.mock import Mock

import pytest
import requests

from finance import deployment
from finance.schema import AppError


def test_deployment_requires_login_csrf_configuration_and_confirmation(app, client, send, monkeypatch):
    update = Mock()
    monkeypatch.setattr(deployment, 'fast_forward', update)
    path = '/deployment-update'
    assert app.test_client().post('/api/v1' + path).status_code == 401
    assert client.post('/api/v1' + path, json={'confirm': True}).status_code == 400
    assert send(path, {'confirm': True}).json['error']['code'] == 'deploy_disabled'
    app.config.update(DEPLOY_UPDATE_BRANCH='main', PYTHONANYWHERE_API_TOKEN='test-token')
    assert send(path, {'confirm': 'true'}).json['error']['code'] == 'deploy_unconfirmed'
    update.assert_not_called()


def test_deployment_reload_runs_after_git_and_keeps_token_private(app, client, send, monkeypatch):
    app.config.update(DEPLOY_UPDATE_BRANCH='main', PYTHONANYWHERE_API_TOKEN='test-token', WRITES_ENABLED=False)
    actions = Mock()
    actions.pull.return_value = 'abc1234'
    actions.reload.return_value = Mock(status_code=200)
    monkeypatch.setattr(deployment, 'fast_forward', actions.pull)
    monkeypatch.setattr(deployment.requests, 'post', actions.reload)
    result = send('/deployment-update', {'confirm': True, 'branch': 'ignored'})
    attempt_id = result.json['data']['request_id']
    assert result.json['data']['commit'] == 'abc1234'
    status = '/api/v1/deployment-status'
    assert app.test_client().get(status).status_code == 401
    query = {'request_id': attempt_id}
    assert client.get(status, query_string=query).json['data']['confirmed'] is False
    app.extensions['deployment_runtime'] = {'commit': 'abc1234', 'started_at': 0}
    assert client.get(status, query_string=query).json['data']['confirmed'] is False
    app.extensions['deployment_runtime'] = {'commit': 'abc1234', 'started_at': 10**12}
    assert client.get(status, query_string=query).json['data']['confirmed'] is True
    assert client.get(status, query_string={'request_id': 'other'}).json['data']['confirmed'] is False
    assert [call[0] for call in actions.mock_calls] == ['pull', 'reload']
    actions.pull.assert_called_once_with('main')
    actions.reload.assert_called_once_with(
        deployment.RELOAD_URL, headers={'Authorization': 'Token test-token'},
        timeout=15, allow_redirects=False,
    )
    settings = client.get('/api/v1/settings')
    assert settings.json['data']['update_branch'] == 'main'
    assert b'test-token' not in result.data + settings.data

    actions.reload.reset_mock()
    actions.pull.side_effect = CalledProcessError(1, 'git', stderr='private output')
    result = send('/deployment-update', {'confirm': True})
    assert result.json['error']['code'] == 'deploy_git_failed'
    assert b'private output' not in result.data
    actions.reload.assert_not_called()

    actions.pull.side_effect = None
    actions.reload.return_value = Mock(status_code=403)
    rejection = send('/deployment-update', {'confirm': True})
    assert rejection.json['error']['code'] == 'deploy_reload_failed'
    assert 'HTTP 403' in rejection.json['error']['message']

    actions.reload.side_effect = requests.Timeout('private output')
    assert send('/deployment-update', {'confirm': True}).json['error']['code'] == 'deploy_reload_unknown'


def test_fast_forward_checks_current_branch_and_clean_tree(monkeypatch):
    origin = 'https://github.com/DohoonSong/finance_page.git'
    git = Mock(side_effect=[origin, 'main', ' M README.md'])
    monkeypatch.setattr(deployment, 'git', git)
    with pytest.raises(AppError) as exc:
        deployment.fast_forward('main')
    assert exc.value.code == 'deploy_dirty'
    assert git.call_count == 3

    git.reset_mock()
    git.side_effect = [origin, 'main', '', '', '', '', 'abc1234']
    assert deployment.fast_forward('main') == 'abc1234'
    assert [call.args for call in git.call_args_list][3:] == [
        ('fetch', '--no-tags', 'origin', 'refs/heads/main'),
        ('merge-base', '--is-ancestor', 'HEAD', 'FETCH_HEAD'),
        ('merge', '--ff-only', 'FETCH_HEAD'),
        ('rev-parse', 'HEAD'),
    ]


@pytest.mark.parametrize(('origin', 'allowed'), [
    ('https://github.com/DohoonSong/finance_page.git', True),
    ('https://github.com/dohoonsong/finance_page/', True),
    ('https://user:test-only@github.com:443/DohoonSong/finance_page.git', True),
    ('git@github.com:DohoonSong/finance_page.git', True),
    ('ssh://git@github.com/DohoonSong/finance_page.git', True),
    ('ssh://git@ssh.github.com:443/DohoonSong/finance_page.git', True),
    ('https://github.com/other/finance_page.git', False),
    ('https://github.com@other.example/DohoonSong/finance_page.git', False),
    ('https://github.com:8080/DohoonSong/finance_page.git', False),
    ('https://github.com/DohoonSong/finance_page.git?query=value', False),
    ('http://github.com/DohoonSong/finance_page.git', False),
])
def test_project_origin_only_accepts_equivalent_github_urls(origin, allowed):
    assert deployment.is_project_origin(origin) is allowed


def test_settings_reads_checked_out_branch_tip_separately_from_running_commit(app, client, monkeypatch):
    running = {'commit': 'running', 'committed_at': '2026-12-07T09:00:00+09:00', 'started_at': 0}
    app.extensions['deployment_runtime'] = running
    git = Mock(side_effect=[
        'feature/current', 'https://github.com/DohoonSong/finance_page.git', '',
        'latest\t2026-12-08T00:11:22+00:00',
    ])
    monkeypatch.setattr(deployment, 'git', git)

    assert 'latest_deployment' not in client.get('/api/v1/settings').json['data']
    git.assert_not_called()
    result = client.get('/api/v1/settings?include_deployment=1').json['data']
    assert result['running_commit'] == 'running'
    assert result['running_committed_at'] == running['committed_at']
    assert result['latest_deployment'] == {
        'branch': 'feature/current', 'commit': 'latest', 'committed_at': '2026-12-08T00:11:22+00:00',
    }
    assert git.call_args_list[2].args == (
        'fetch', '--no-tags', '--no-write-fetch-head', '--no-auto-maintenance', '--refmap=', 'origin',
        '+refs/heads/feature/current:refs/finance/deployment-preview/feature/current',
    )
    assert git.call_args_list[2].kwargs == {'timeout': 8}

    git.side_effect = ['feature/current', 'https://github.com/DohoonSong/finance_page.git',
                       CalledProcessError(1, 'git', stderr='private output')]
    response = client.get('/api/v1/settings?include_deployment=1')
    assert response.json['data']['latest_deployment'] == {'branch': 'feature/current'}
    assert response.json['data']['running_commit'] == 'running'
    assert b'private output' not in response.data


def test_capture_runtime_reads_hash_and_commit_timestamp_together(monkeypatch):
    git = Mock(return_value='abc1234\t2026-12-08T00:11:22+00:00')
    monkeypatch.setattr(deployment, 'git', git)
    runtime = deployment.capture_runtime()
    assert (runtime['commit'], runtime['committed_at']) == ('abc1234', '2026-12-08T00:11:22+00:00')
    git.assert_called_once_with('log', '-1', '--format=%H%x09%cI', 'HEAD')
