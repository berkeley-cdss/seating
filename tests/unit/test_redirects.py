"""
Where staff end up after an action. Each redirect names its page by endpoint (views.<name>), so a
wrong name would only show up as a 500 once someone takes that action.
"""
import pytest

from server.models import db, Exam, Offering, Room, SeatAssignment, Student

OFFERING_URL = '/offerings/1234567/'
EXAM_URL = '/offerings/1234567/exams/midterm1'
STUDENTS_URL = f'{EXAM_URL}/students/'

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False)


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def _lands_on(response, path):
    assert response.status_code == 302
    assert response.location.endswith(path)


def test_home_sends_signed_in_users_to_their_offerings(staff):
    _lands_on(staff.get('/'), '/offerings')


def test_importing_with_nothing_left_to_import(staff):
    # user 1's only Canvas course as staff is already set up
    _lands_on(staff.get('/offerings/new'), '/offerings')


def test_importing_without_choosing_a_course(seeded_db, login_as):
    # user 2 teaches 2345678: take it out so there is a course to import
    db.session.delete(Offering.query.filter_by(canvas_id='2345678').one())
    db.session.commit()
    _lands_on(login_as(2).post('/offerings/new', data={'submit': 'y'}), '/offerings')


def test_new_exam(staff):
    response = staff.post('/offerings/1234567/exams/new/',
                          data={'name': 'final', 'display_name': 'Final', 'active': 'y', 'submit': 'y'})
    _lands_on(response, OFFERING_URL)
    assert Exam.query.filter_by(name='final').one().is_active
    assert not db.session.get(Exam, 1).is_active


@pytest.mark.parametrize('display_name, name', [
    ('Midterm 2', 'midterm_2'),
    ('Final - Makeup (Room B)', 'final_makeup_room_b'),
    ('Midterm1', 'midterm1_2'),
    ('  Midterm 2  ', 'midterm_2'),
    (' Midterm', 'midterm'),
    ('- Final -', 'final'),
    ('a__b', 'a_b'),
    ('a _ b', 'a_b'),
])
def test_new_exam_internal_name_comes_from_display_name(staff, display_name, name):
    _create_exam(staff, display_name)
    exam = Exam.query.filter_by(offering_canvas_id='1234567', name=name).one()
    assert exam.display_name == display_name.strip()
    assert staff.get(f'/offerings/1234567/exams/{name}/').status_code == 200


# Input: staff, a logged-in test client; display_name, the name to type in.
# Output: the response from submitting the create-exam form.
def _create_exam(staff, display_name):
    return staff.post('/offerings/1234567/exams/new/', data={'display_name': display_name, 'submit': 'y'})


def test_repeated_display_names_get_numbered(staff):
    for _ in range(3):
        _create_exam(staff, 'Final')
    exams = Exam.query.filter_by(offering_canvas_id='1234567', display_name='Final')
    assert sorted(exam.name for exam in exams) == ['final', 'final_2', 'final_3']


@pytest.mark.parametrize('display_name, error', [
    ('!!!', 'Exam name must contain a letter or number.'),
    ('_', 'Exam name must contain a letter or number.'),
    ('_ _', 'Exam name must contain a letter or number.'),
    ('New', 'Exam name cannot start with new, offerings, exams or student.'),
    ('New Final', 'Exam name cannot start with new, offerings, exams or student.'),
    ('Student Final', 'Exam name cannot start with new, offerings, exams or student.'),
])
def test_new_exam_rejects_names_with_no_usable_internal_name(staff, display_name, error):
    exam_count = Exam.query.count()
    response = _create_exam(staff, display_name)
    assert response.status_code == 200
    assert error in response.get_data(as_text=True)
    assert Exam.query.count() == exam_count


def test_editing_an_exam_allows_any_nonblank_display_name(staff):
    # editing never changes the internal name, so only blank names are refused
    staff.post(f'{EXAM_URL}/edit/', data={'display_name': 'New Final!!', 'submit': 'y'})
    assert db.session.get(Exam, 1).display_name == 'New Final!!'


def test_long_repeated_name_keeps_its_number(staff):
    display_name = 'a' * 255
    _create_exam(staff, display_name)
    _create_exam(staff, display_name)
    names = sorted(exam.name for exam in Exam.query.filter_by(display_name=display_name))
    assert names == ['a' * 253 + '_2', 'a' * 255]


def test_cutting_a_long_name_does_not_leave_double_underscores(staff):
    # the second exam's name is cut to 'aaa…a_' to make room for '_2': drop that '_'
    display_name = 'a' * 252 + ' bb'
    _create_exam(staff, display_name)
    _create_exam(staff, display_name)
    names = sorted(exam.name for exam in Exam.query.filter_by(display_name=display_name))
    assert names == ['a' * 252 + '_2', 'a' * 252 + '_bb']


@pytest.mark.parametrize('display_name', ['', ' ', '  \t  '])
def test_new_exam_rejects_blank_display_name(staff, display_name):
    exam_count = Exam.query.count()
    response = _create_exam(staff, display_name)
    assert response.status_code == 200
    assert 'Exam name cannot be blank.' in response.get_data(as_text=True)
    assert Exam.query.count() == exam_count


def test_new_exam_rejects_display_name_over_255_characters(staff):
    exam_count = Exam.query.count()
    response = _create_exam(staff, 'a' * 256)
    assert response.status_code == 200
    assert 'Exam name must be 255 characters or fewer.' in response.get_data(as_text=True)
    assert Exam.query.count() == exam_count


def test_editing_an_exam_rejects_blank_display_name(staff):
    response = staff.post(f'{EXAM_URL}/edit/', data={'display_name': ' ', 'submit': 'y'})
    assert response.status_code == 200
    assert 'Exam name cannot be blank.' in response.get_data(as_text=True)
    assert db.session.get(Exam, 1).display_name == 'Midterm 1'


def test_new_exam_left_inactive(staff):
    response = staff.post('/offerings/1234567/exams/new/',
                          data={'name': 'final', 'display_name': 'Final', 'submit': 'y'})
    _lands_on(response, OFFERING_URL)
    assert not Exam.query.filter_by(name='final').one().is_active
    assert db.session.get(Exam, 1).is_active


def test_new_exam_left_inactive_with_no_active_exam(staff):
    db.session.get(Exam, 1).is_active = False
    db.session.commit()
    response = staff.post('/offerings/1234567/exams/new/',
                          data={'name': 'final', 'display_name': 'Final', 'submit': 'y'})
    _lands_on(response, OFFERING_URL)
    with staff.session_transaction() as session:
        assert ('info', 'No active exam left. The first exam is activated by default.') in session['_flashes']
    assert [e.name for e in Exam.query.filter_by(offering_canvas_id='1234567', is_active=True)] == ['midterm1']


def test_cancelling_an_exam_edit(staff):
    response = staff.post(f'{EXAM_URL}/edit/', data={'display_name': 'Renamed', 'cancel': 'y'})
    _lands_on(response, OFFERING_URL)
    assert db.session.get(Exam, 1).display_name == 'Midterm 1'


def test_toggling_an_exam(staff):
    _lands_on(staff.post(f'{EXAM_URL}/toggle/'), OFFERING_URL)


def test_deleting_a_room(staff):
    room = Room.query.filter_by(exam_id=1).first()
    _lands_on(staff.post(f'{EXAM_URL}/rooms/{room.id}/delete'), f'{EXAM_URL}/')


def test_deleting_an_exam(staff):
    _lands_on(staff.post(f'{EXAM_URL}/delete/'), OFFERING_URL)
    assert db.session.get(Exam, 1) is None


def test_cancelling_a_room_edit(staff):
    room = Room.query.filter_by(exam_id=1).first()
    response = staff.post(f'{EXAM_URL}/rooms/{room.id}/edit', data={'display_name': 'Renamed', 'cancel': 'y'})
    _lands_on(response, f'{EXAM_URL}/')


def test_cancelling_a_student_edit(staff):
    response = staff.post(f'{STUDENTS_URL}1/edit', data={'new_email': 'renamed@example.com', 'cancel': 'y'})
    _lands_on(response, STUDENTS_URL)


def test_cancelling_a_bulk_student_edit(staff):
    _lands_on(staff.post(f'{STUDENTS_URL}edit', data={'cancel': 'y'}), STUDENTS_URL)


def test_deleting_all_assignments(staff):
    _lands_on(staff.post(f'{STUDENTS_URL}assign/', data={'delete_all': 'y'}), STUDENTS_URL)
    assert SeatAssignment.query.count() == 0


@pytest.mark.parametrize('seated', [True, False])
def test_deleting_one_assignment(staff, seated):
    student = db.session.get(Student, 1)
    if not seated and student.assignment:
        db.session.delete(student.assignment)
        db.session.commit()
    _lands_on(staff.post(f'{STUDENTS_URL}1/assign/', data={'just_delete': 'y'}), STUDENTS_URL)
    assert db.session.get(Student, 1).assignment is None


def test_logging_out(staff):
    _lands_on(staff.post('/logout/'), '/')


@pytest.mark.app_config(MOCK_CANVAS=False)
def test_real_canvas_without_a_token_sends_you_to_log_in(staff):
    # signed in to the app, but the session has no Canvas token to call Canvas with
    _lands_on(staff.get('/offerings'), '/login/')
