import re
import threading

import requests
from flask import current_app

from server.services.c1c import fake_data

# seconds to wait for C1C, so a slow response can't hold a request thread until gunicorn gives
# up on it; the student's photo shows the placeholder instead
TIMEOUT = 10

# at most this many C1C calls run at once, so a slow C1C can't take all of gunicorn's threads
# (GUNICORN_THREADS in the Dockerfile, 8): keep it below that. As in sections.
MAX_C1C_CALLS = 4
c1c_slots = threading.BoundedSemaphore(MAX_C1C_CALLS)
# seconds a photo waits for a free C1C slot before showing the placeholder
SLOT_WAIT = 1

# how each kept image type's file starts. C1C sends JPEGs (as image/jpeg). The type is taken from
# the bytes, not C1C's Content-Type, so an odd header can't lose a photo, and anything else, like
# SVG (which can hold a script) or an error page, is never kept or sent on from this site.
PHOTO_SIGNATURES = (
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
    (b'GIF87a', 'image/gif'),
    (b'GIF89a', 'image/gif'),
)

# saves one photo at a time. cachelib's FileSystemCache counts its files in a file it reads and then
# rewrites, with no lock, so photos saved at once by gunicorn's threads could lose count, and the
# cache could outgrow CACHE_THRESHOLD.
cache_lock = threading.Lock()


class C1CUnavailable(Exception):
    """
    C1C failed, was busy, or answered with something that isn't a photo, so whether the student has
    one is unknown: unlike "no photo" (None), the placeholder shown instead mustn't be kept.
    """


def is_mock_c1c() -> bool:
    return current_app.config['MOCK_C1C'] and \
        current_app.config['FLASK_ENV'].lower() != 'production'


def photo_type(photo: bytes):
    """The photo's type (like image/jpeg) if it's a JPEG, PNG, GIF or WebP, otherwise None."""
    for signature, content_type in PHOTO_SIGNATURES:
        if photo.startswith(signature):
            return content_type
    if photo[:4] == b'RIFF' and photo[8:12] == b'WEBP':
        return 'image/webp'
    return None


class C1C:
    def __init__(self, api_domain, username, password):
        self.api_domain = api_domain
        self.username = username
        self.password = password

    def _make_request(self, path, method='GET'):
        url = f'{self.api_domain}{path}'
        return requests.request(method, url, auth=(self.username, self.password), timeout=TIMEOUT)

    def get_student_photo(self, sid):
        """
        The student's photo, or None if they have none (C1C answers 404). Raises C1CUnavailable if
        C1C is down, slow or busy, or answers with anything else.
        """
        # it goes into the url path: anything but digits could point the request elsewhere
        if not re.fullmatch(r'[0-9]+', sid or ''):
            return None
        if is_mock_c1c():
            return fake_data.get_fake_photo(sid)
        # without C1C settings (as in development) there's no photo to ask for, as in sections
        if not (self.api_domain and self.username and self.password):
            return None
        # skip C1C when MAX_C1C_CALLS calls are already running after a short wait, rather than
        # hold this thread for long
        if not c1c_slots.acquire(timeout=SLOT_WAIT):
            current_app.logger.warning('C1C was busy for a student photo')
            raise C1CUnavailable()
        # C1C being down or slow shows the placeholder photo; any other error is a bug and is raised
        try:
            r = self._make_request(f'/c1c-api/v1/photo/{sid}')
        except requests.RequestException as error:
            # the error's message has the url, and so the student id: log only its type
            current_app.logger.warning("Couldn't reach C1C for a student photo: %s", type(error).__name__)
            raise C1CUnavailable() from None
        finally:
            c1c_slots.release()
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            # such as 401 for bad credentials
            current_app.logger.warning('C1C answered a student photo request with HTTP %d', r.status_code)
            raise C1CUnavailable()
        # C1C, or a gateway in front of it, can answer 200 with an empty body or an HTML or JSON error
        # page; don't keep that as the student's photo
        if photo_type(r.content) is None:
            sent_type = r.headers.get('Content-Type', '').split(';')[0].strip()
            current_app.logger.warning('C1C answered a student photo request with something that '
                                       'is not a photo (%d bytes, type %s)', len(r.content), sent_type or 'none')
            raise C1CUnavailable()
        return r.content


def get_c1c_client():
    """A C1C client for the current app's config."""
    config = current_app.config
    return C1C(config['C1C_API_DOMAIN'], config['C1C_API_USERNAME'],
               config['C1C_API_PASSWORD'])


def get_photo(sid):
    """
    The student's photo, from the server's cache or else from C1C, which saves it for
    C1C_PHOTO_CACHE_LIFE seconds; or None if they have none. Raises C1CUnavailable as
    C1C.get_student_photo does.
    """
    from server.cache import cache_key_photo, cache_life_photo, cache_store
    photo = cache_store.get(cache_key_photo(sid))
    if photo is not None:
        return photo
    photo = get_c1c_client().get_student_photo(sid)
    if photo is not None:
        with cache_lock:
            cache_store.set(cache_key_photo(sid), photo, timeout=cache_life_photo())
    return photo
