"""
Messages wait in the session cookie until a page shows them, and a browser drops a cookie over 4 KB,
along with every message in it. So a message that names students, emails or courses lists ten of
them and says how many more, however large the class.
"""
from types import SimpleNamespace

import pytest

import server.services.canvas as canvas_client

EXAM_URL = '/offerings/1234567/exams/midterm1'
# browsers keep cookies up to 4096 bytes, name and attributes included
COOKIE_LIMIT = 4096

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False)

IMPORT_OPTIONS = {
    'revalidate_existing_assignments': 'y',
    'assignment_import_strategy': 'revalidate',
    'updated_student_info_import_strategy': 'merge',
    'updated_preference_import_strategy': 'merge',
    'new_student_import_strategy': 'append',
    'missing_student_import_strategy': 'ignore',
    'submit': 'y',
}


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def session_cookie_size(response):
    return max((len(header) for header in response.headers.getlist('Set-Cookie') if header.startswith('session=')),
               default=0)


def test_a_short_list_is_given_in_full():
    from server.views import _some_of
    assert _some_of(['b@x.edu', 'a@x.edu']) == 'a@x.edu, b@x.edu'


def test_a_long_list_gives_ten_and_how_many_more():
    from server.views import _some_of
    assert _some_of([f'student{n:03}' for n in range(25)]) == \
        ', '.join(f'student{n:03}' for n in range(10)) + ' and 15 more'


def test_reimporting_a_large_class_keeps_the_session_cookie_small(staff):
    roster = 'canvas id,email,name\n' + ''.join(
        f'{900000 + n},student{n}@berkeley.edu,"Lastname{n}, Firstname{n}"\n' for n in range(400))
    staff.post(f'{EXAM_URL}/students/import/', data={**IMPORT_OPTIONS, 'text': roster})
    staff.get(f'{EXAM_URL}/students/')  # shows, and so clears, the first import's messages

    # every student is in the import again, so every one of them is "updated"
    response = staff.post(f'{EXAM_URL}/students/import/', data={**IMPORT_OPTIONS, 'text': roster})

    assert response.status_code == 302
    assert 0 < session_cookie_size(response) < COOKIE_LIMIT
    [updated] = [message for message in flashes(staff) if message.startswith('Updated students: ')]
    assert updated.endswith(' and 390 more')


def test_skipped_canvas_courses_are_named(staff, monkeypatch):
    skipped = [SimpleNamespace(id=1, name='CS 999 Sandbox'), SimpleNamespace(id=2)]
    real = canvas_client.get_user_courses_categorized

    def with_skipped(user):
        staff_courses, student_courses, others, _ = real(user)
        return staff_courses, student_courses, others, skipped
    monkeypatch.setattr(canvas_client, 'get_user_courses_categorized', with_skipped)

    page = staff.get('/offerings/new', follow_redirects=True).get_data(as_text=True)

    assert 'Skipped 2 bCourses courses without a name, code or start date: CS 999 Sandbox, course 2' in page
    assert '__' not in page.split('Skipped', 1)[1].split('</span>', 1)[0]
