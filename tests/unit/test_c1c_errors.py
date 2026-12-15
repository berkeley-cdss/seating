"""
C1C failures show the placeholder photo and are logged; errors that aren't C1C's are raised.
"""
import logging

import pytest
import requests

import server.services.c1c as c1c


class FakeResponse:
    def __init__(self, status_code, content=b''):
        self.status_code = status_code
        self.content = content


def photo_with(app, monkeypatch, request):
    monkeypatch.setattr(requests, 'request', request)
    with app.app_context():
        return c1c.C1C('https://c1c.example.edu', 'user', 'password').get_student_photo('12345678')


@pytest.mark.app_config(MOCK_C1C=False)
def test_photo_is_returned(app, monkeypatch):
    assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(200, b'jpeg')) == b'jpeg'


@pytest.mark.app_config(MOCK_C1C=False)
def test_unreachable_c1c_is_logged(app, monkeypatch, caplog):
    def refuse(method, url, **kwargs):
        raise requests.ConnectionError(f'Max retries exceeded with url: {url}')
    with caplog.at_level(logging.WARNING):
        assert photo_with(app, monkeypatch, refuse) is None
    assert "Couldn't reach C1C for a student photo: ConnectionError" in caplog.text
    assert '12345678' not in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_a_missing_photo_is_not_logged(app, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(404)) is None
    assert 'C1C' not in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_an_error_status_is_logged(app, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(401)) is None
    assert 'HTTP 401' in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_other_errors_are_raised(app, monkeypatch):
    def broken(method, url, **kwargs):
        raise TypeError('a bug')
    with pytest.raises(TypeError):
        photo_with(app, monkeypatch, broken)
