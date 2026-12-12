"""
Course roles are saved from Canvas at sign-in, and again whenever the import page (/offerings/new) loads.
The offerings page lists courses by the saved roles, without asking Canvas, so that a slow or failing
Canvas doesn't slow it down or break it. The mock Canvas has Jimmy Xu (user 2) as a student of 1234567 and a TA of 2345678, and
Yu Long (user 1, Canvas id 123456) as a TA of 1234567 and a student of 4567890.
"""
from html import unescape

import pytest
import requests
from canvasapi.exceptions import CanvasException, InvalidAccessToken

import server.services.canvas as canvas_client
from server.models import Offering, User, db
from server.services.canvas.fake_data import FAKE_USERS


def _make_roles_stale(user_id):
    """Saves roles that no longer match Canvas, as if from an old sign-in."""
    user = db.session.get(User, user_id)
    user.staff_offerings = set()
    user.student_offerings = {'3456789'}
    db.session.commit()


@pytest.fixture()
def canvas_fails(monkeypatch):
    """Makes every request for a user from Canvas fail with the error given."""
    def fail_with(error):
        def get_user(*args, **kwargs):
            raise error
        monkeypatch.setattr(canvas_client, 'get_user', get_user)
    return fail_with


def test_offerings_page_lists_courses_by_saved_roles_without_canvas(seeded_db, login_as, canvas_fails):
    _make_roles_stale(2)
    canvas_fails(AssertionError('the offerings page asked Canvas'))
    response = login_as(2).get('/offerings')
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    # the saved roles, not Canvas's: a student of 3456789, and in neither of Canvas's courses
    assert Offering.query.filter_by(canvas_id='3456789').one().name in page.split('Student Course Offerings')[1]
    for canvas_id in ('1234567', '2345678'):
        offering = Offering.query.filter_by(canvas_id=canvas_id).one_or_none()
        if offering:
            assert offering.name not in page


def test_offerings_page_lists_other_courses(seeded_db, login_as):
    user = db.session.get(User, 2)
    user.staff_offerings, user.student_offerings, user.other_offerings = set(), set(), {'1234567'}
    db.session.commit()
    page = login_as(2).get('/offerings').get_data(as_text=True)
    assert Offering.query.filter_by(canvas_id='1234567').one().name in page.split('Other Course Offerings')[1]


def test_import_page_saves_roles_from_canvas(seeded_db, login_as):
    _make_roles_stale(2)
    login_as(2).get('/offerings/new')
    user = db.session.get(User, 2)
    assert user.staff_offerings == {'2345678'}
    assert user.student_offerings == {'1234567'}


def test_course_added_since_sign_in_opens_after_import_page(seeded_db, login_as):
    _make_roles_stale(2)
    client = login_as(2)
    assert client.get('/offerings/1234567/').status_code == 403
    client.get('/offerings/new')
    assert client.get('/offerings/1234567/').status_code == 200


def test_course_removed_since_sign_in_closes_after_import_page(seeded_db, login_as):
    _make_roles_stale(2)
    client = login_as(2)
    client.get('/offerings/new')
    assert client.get('/offerings/3456789/').status_code == 403


@pytest.mark.parametrize('error', [requests.Timeout('read timed out'), requests.ConnectionError('refused'),
                                   CanvasException('Internal Server Error')])
def test_import_page_says_when_canvas_fails(seeded_db, login_as, canvas_fails, error):
    _make_roles_stale(2)
    canvas_fails(error)
    client = login_as(2)
    response = client.get('/offerings/new')
    assert response.status_code == 302
    assert response.location.endswith('/offerings')
    assert "Couldn't get your courses from bCourses" in unescape(client.get('/offerings').get_data(as_text=True))
    # the saved roles are kept
    assert db.session.get(User, 2).student_offerings == {'3456789'}


def test_import_page_signs_in_again_when_the_token_has_expired(seeded_db, login_as, canvas_fails):
    canvas_fails(InvalidAccessToken('expired'))
    response = login_as(2).get('/offerings/new')
    assert response.status_code == 302
    assert response.location.endswith('/login')


@pytest.fixture()
def canvas_signs_in_as_yu_long(app, monkeypatch):
    """Makes the OAuth callback succeed as Yu Long."""
    provider = app.extensions['seating_oauth_provider']
    monkeypatch.setattr(provider, 'authorize_access_token',
                        lambda: {'access_token': 'dev_access_token', 'user': FAKE_USERS['123456']})


def _saved_roles(canvas_id):
    user = User.query.filter_by(canvas_id=canvas_id).one()
    return user.staff_offerings, user.student_offerings


def test_first_sign_in_saves_roles(seeded_db, client, canvas_signs_in_as_yu_long):
    db.session.delete(db.session.get(User, 1))
    db.session.commit()
    assert client.get('/authorized/').status_code == 302
    assert _saved_roles('123456') == ({'1234567'}, {'4567890'})


def test_sign_in_updates_saved_roles(seeded_db, client, canvas_signs_in_as_yu_long):
    _make_roles_stale(1)
    assert client.get('/authorized/').status_code == 302
    assert _saved_roles('123456') == ({'1234567'}, {'4567890'})


def test_sign_in_says_when_canvas_fails(seeded_db, client, canvas_signs_in_as_yu_long, canvas_fails):
    _make_roles_stale(1)
    canvas_fails(requests.Timeout('read timed out'))
    response = client.get('/authorized/')
    assert response.status_code == 302
    assert "Couldn't get your courses from bCourses" in unescape(client.get(response.location).get_data(as_text=True))
    # not signed in, and the saved roles are kept
    assert client.get('/offerings').status_code == 302
    assert _saved_roles('123456') == (set(), {'3456789'})


def test_sign_in_saves_other_courses(seeded_db, client, canvas_signs_in_as_yu_long, monkeypatch):
    monkeypatch.setattr(canvas_client, 'get_user_courses_categorized',
                        lambda user: ([], [], [type('Course', (), {'id': 5678901})()], []))
    client.get('/authorized/')
    assert User.query.filter_by(canvas_id='123456').one().other_offerings == {'5678901'}


@pytest.mark.app_config(MOCK_CANVAS=False)
def test_canvas_requests_for_the_user_time_out(app, monkeypatch):
    """A hung Canvas gives up within the connect limit; a slow page of courses gets the read limit."""
    from requests.adapters import HTTPAdapter
    timeouts = []

    def send(self, request, **kwargs):
        timeouts.append(kwargs.get('timeout'))
        raise requests.ConnectTimeout("Canvas didn't answer")

    monkeypatch.setattr(HTTPAdapter, 'send', send)
    with app.app_context(), pytest.raises(requests.ConnectTimeout):
        canvas_client.get_user(123456, 'token')
    assert timeouts == [canvas_client.USER_TIMEOUT] == [(5, 30)]
