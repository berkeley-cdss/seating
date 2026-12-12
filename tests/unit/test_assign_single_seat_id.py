"""
The seat ID that staff type on the single-student assign page must name one of the exam's seats.
Anything else is sent back with a message, without touching the student's seat. Postgres raised a 500
on a non-numeric ID, so such an ID never reaches the database.
"""
import pytest

from server.models import db, Exam, Room, Seat, Student

ASSIGN_URL = '/offerings/1234567/exams/midterm1/students/1/assign/'  # Jimmy Xu, in seat 1

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False)


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def seat_of_student_1():
    db.session.expire_all()
    return db.session.get(Student, 1).assignment.seat_id


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


@pytest.mark.parametrize('seat_id', ['A12', '3a', '-3', '3.0', '²', '999999', '9' * 20, '9' * 5000])
def test_a_seat_id_that_names_no_seat_is_sent_back(staff, seat_id):
    response = staff.post(ASSIGN_URL, data={'seat_id': seat_id, 'ignore_restrictions': 'y', 'submit': 'y'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith(ASSIGN_URL)
    assert seat_of_student_1() == 1
    [message] = flashes(staff)
    shown = seat_id if len(seat_id) <= 20 else seat_id[:20] + '…'
    assert message.startswith(f"This exam has no seat with ID {shown!r}.")


def test_a_seat_of_another_exam_is_sent_back(staff):
    other_exam = Exam(offering_canvas_id='1234567', name='final', display_name='Final', is_active=True)
    other_room = Room(exam=other_exam, name='room', display_name='Room')
    other_seat = Seat(room=other_room, name='Z1', attributes=set())
    db.session.add_all([other_exam, other_room, other_seat])
    db.session.commit()
    other_seat_id = other_seat.id

    response = staff.post(ASSIGN_URL, data={'seat_id': str(other_seat_id), 'ignore_restrictions': 'y', 'submit': 'y'})

    assert response.status_code == 302
    assert seat_of_student_1() == 1
    [message] = flashes(staff)
    assert message.startswith(f"This exam has no seat with ID '{other_seat_id}'.")


def test_a_seat_of_the_exam_is_assigned(staff):
    response = staff.post(ASSIGN_URL, data={'seat_id': ' 3 ', 'ignore_restrictions': 'y', 'submit': 'y'})

    assert response.status_code == 302
    assert seat_of_student_1() == 3


def test_a_request_without_a_seat_id_gets_a_random_seat(staff):
    response = staff.post(ASSIGN_URL, data={'ignore_restrictions': 'y', 'submit': 'y'})

    assert response.status_code == 302
    assert seat_of_student_1() not in (None, 1)
