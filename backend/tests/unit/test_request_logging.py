import pytest

from backend.core.request_logging import _encode_header_value


@pytest.mark.parametrize('name,value,secrets', [
    ('Cookie', 'theme=light; session=private-session; csrf=private-csrf', ['light', 'private-session', 'private-csrf']),
    ('Set-Cookie', 'session=private-session; HttpOnly; Path=/', ['private-session']),
    ('Authorization', 'Bearer private-key', ['private-key']),
    ('X-CSRF-Token', 'private-csrf', ['private-csrf']),
])
def test_all_credential_values_are_redacted(name, value, secrets):
    encoded = _encode_header_value(name, value)
    assert '<token:' in encoded
    assert all(secret not in encoded for secret in secrets)
    assert encoded == _encode_header_value(name, value)
