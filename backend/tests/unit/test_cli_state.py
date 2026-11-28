import stat

import pytest

from cli.state import LocalState


def test_saved_project_survives_logout_and_is_scoped_to_account_and_backend(tmp_path):
    state = LocalState(tmp_path / 'config')
    directory = tmp_path / 'sample'
    directory.mkdir()
    project = state.project('https://backend.example', 'alice', str(directory), 'demo')
    state.save_credentials('https://backend.example', {'token': 'secret', 'user_id': 'alice'})
    assert stat.S_IMODE(state.path.stat().st_mode) == 0o600
    assert state.project('https://backend.example', 'alice', 'demo')['id'] == project['id']
    state.forget_credentials('https://backend.example')
    assert state.credentials('https://backend.example') is None
    assert state.project('https://backend.example', 'alice', str(directory))['id'] == project['id']
    assert state.project('https://backend.example', 'bob', str(directory))['id'] != project['id']
    assert state.project('https://other.example', 'alice', str(directory))['id'] != project['id']
    assert 'secret' not in state.path.read_text()


def test_credentials_symlink_is_not_followed(tmp_path):
    state = LocalState(tmp_path / 'config')
    state.directory.mkdir()
    target = tmp_path / 'outside'
    target.write_text('{"servers": {}}')
    state.path.symlink_to(target)
    with pytest.raises(OSError):
        state.read()
    assert target.read_text() == '{"servers": {}}'
