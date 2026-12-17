"""
C1C failures, and replies that aren't photos, raise C1CUnavailable and are logged, so the photo shows
the placeholder without the browser keeping it; errors that aren't C1C's are raised.
"""
import logging

import pytest
import requests

import server.services.c1c as c1c

# how a JPEG and a PNG start, as C1C would send them
JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF'
PNG = b'\x89PNG\r\n\x1a\n\x00\x00'


class FakeResponse:
    def __init__(self, status_code, content=b'', content_type=None):
        self.status_code = status_code
        self.content = content
        self.headers = {'Content-Type': content_type} if content_type else {}


def photo_with(app, monkeypatch, request):
    monkeypatch.setattr(requests, 'request', request)
    with app.app_context():
        return c1c.C1C('https://c1c.example.edu', 'user', 'password').get_student_photo('12345678')


@pytest.mark.app_config(MOCK_C1C=False)
def test_photo_is_returned(app, monkeypatch):
    assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(200, JPEG, 'image/jpeg')) == JPEG


@pytest.mark.app_config(MOCK_C1C=False)
@pytest.mark.parametrize('content_type', ['application/octet-stream', 'image/jpg', None])
def test_a_photo_is_kept_whatever_content_type_c1c_gives_it(app, monkeypatch, content_type):
    assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(200, JPEG, content_type)) == JPEG


@pytest.mark.app_config(MOCK_C1C=False)
@pytest.mark.parametrize('content, content_type', [
    (b'', 'image/jpeg'),
    (b'<html>Server error</html>', 'text/html'),
    (b'<html>Server error</html>', None),
    # an SVG can hold a script, so it isn't kept, even when C1C calls it a JPEG
    (b'<svg><script>alert(1)</script></svg>', 'image/svg+xml'),
    (b'<svg><script>alert(1)</script></svg>', 'image/jpeg'),
])
def test_a_reply_that_is_not_a_photo_is_unavailable_and_logged(app, monkeypatch, caplog, content, content_type):
    with caplog.at_level(logging.WARNING), pytest.raises(c1c.C1CUnavailable):
        photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(200, content, content_type))
    assert 'is not a photo' in caplog.text
    assert '12345678' not in caplog.text


@pytest.mark.parametrize('photo, content_type', [
    (JPEG, 'image/jpeg'), (PNG, 'image/png'), (b'GIF89a...', 'image/gif'), (b'GIF87a...', 'image/gif'),
    (b'RIFF\x00\x00\x00\x00WEBPVP8 ', 'image/webp'), (b'RIFF\x00\x00\x00\x00WAVEfmt ', None),
    (b'<svg/>', None), (b'\xff\xd8', None), (b'', None),
])
def test_photo_types_are_told_by_their_first_bytes(photo, content_type):
    assert c1c.photo_type(photo) == content_type


@pytest.mark.app_config(MOCK_C1C=False)
def test_unreachable_c1c_is_logged(app, monkeypatch, caplog):
    def refuse(method, url, **kwargs):
        raise requests.ConnectionError(f'Max retries exceeded with url: {url}')
    with caplog.at_level(logging.WARNING), pytest.raises(c1c.C1CUnavailable):
        photo_with(app, monkeypatch, refuse)
    assert "Couldn't reach C1C for a student photo: ConnectionError" in caplog.text
    assert '12345678' not in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_a_missing_photo_is_not_logged(app, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(404)) is None
    assert 'C1C' not in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_an_error_status_is_logged(app, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING), pytest.raises(c1c.C1CUnavailable):
        photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(401))
    assert 'HTTP 401' in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
@pytest.mark.parametrize('missing', ['api_domain', 'username', 'password'])
def test_without_c1c_settings_there_is_no_photo(app, monkeypatch, missing):
    monkeypatch.setattr(requests, 'request', lambda method, url, **kwargs: pytest.fail('C1C was asked'))
    client = c1c.C1C('https://c1c.example.edu', 'user', 'password')
    setattr(client, missing, None)
    with app.app_context():
        assert client.get_student_photo('12345678') is None


@pytest.mark.app_config(MOCK_C1C=False)
def test_other_errors_are_raised(app, monkeypatch):
    def broken(method, url, **kwargs):
        raise TypeError('a bug')
    with pytest.raises(TypeError):
        photo_with(app, monkeypatch, broken)


@pytest.mark.app_config(MOCK_C1C=False)
def test_c1c_is_skipped_when_every_slot_is_still_in_use(app, monkeypatch, caplog):
    monkeypatch.setattr(c1c, 'SLOT_WAIT', 0.01)
    for _ in range(c1c.MAX_C1C_CALLS):
        c1c.c1c_slots.acquire()
    try:
        with caplog.at_level(logging.WARNING), pytest.raises(c1c.C1CUnavailable):
            photo_with(app, monkeypatch, lambda method, url, **kwargs: pytest.fail('C1C was asked'))
    finally:
        for _ in range(c1c.MAX_C1C_CALLS):
            c1c.c1c_slots.release()
    assert 'C1C was busy' in caplog.text


@pytest.mark.app_config(MOCK_C1C=False)
def test_a_photo_waits_briefly_for_a_free_slot_and_gives_it_back(app, monkeypatch):
    waits = []

    class Slots:
        def acquire(self, timeout):
            waits.append(timeout)
            return True

        def release(self):
            waits.append('released')

    monkeypatch.setattr(c1c, 'c1c_slots', Slots())
    assert photo_with(app, monkeypatch, lambda method, url, **kwargs: FakeResponse(200, JPEG)) == JPEG
    assert waits == [c1c.SLOT_WAIT, 'released']


@pytest.mark.app_config(MOCK_C1C=False)
def test_a_failed_call_gives_its_slot_back(app, monkeypatch):
    def time_out(method, url, **kwargs):
        raise requests.Timeout()
    with pytest.raises(c1c.C1CUnavailable):
        photo_with(app, monkeypatch, time_out)
    # every slot is free again
    assert all(c1c.c1c_slots.acquire(blocking=False) for _ in range(c1c.MAX_C1C_CALLS))
    for _ in range(c1c.MAX_C1C_CALLS):
        c1c.c1c_slots.release()


@pytest.mark.app_config(MOCK_C1C=False, C1C_API_DOMAIN='https://c1c.example.edu', C1C_API_USERNAME='user',
                        C1C_API_PASSWORD='password')
def test_photos_are_saved_to_the_cache_one_at_a_time(app, monkeypatch):
    from server.cache import cache_key_photo, cache_store
    held = []
    real_set = cache_store.set

    def set_and_check(*args, **kwargs):
        held.append(c1c.cache_lock.locked())
        return real_set(*args, **kwargs)

    monkeypatch.setattr(requests, 'request', lambda method, url, **kwargs: FakeResponse(200, JPEG))
    with app.app_context():
        cache_store.delete(cache_key_photo('12345678'))
        monkeypatch.setattr(cache_store, 'set', set_and_check)
        try:
            assert c1c.get_photo('12345678') == JPEG
        finally:
            cache_store.delete(cache_key_photo('12345678'))
    assert held == [True]
    assert not c1c.cache_lock.locked()


def test_the_cache_keeps_enough_photos_for_a_large_exam(app):
    from server.cache import cache_store
    with app.app_context():
        assert cache_store.cache._threshold == 1500
