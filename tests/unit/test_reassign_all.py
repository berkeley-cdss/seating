"""
"Reassign all" replaces every seat assignment of an exam at once: all of it, or, if the new seats
can't be found, none of it.
"""
import pytest
from sqlalchemy.exc import OperationalError

import server.views
from server.models import db, Exam, SeatAssignment, Student

ASSIGN_URL = '/offerings/1234567/exams/midterm1/students/assign/'

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False)


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def seats():
    """Each student's seat id, by student id (None for a student without one)."""
    db.session.expire_all()
    return {student.id: student.assignment.seat_id if student.assignment else None
            for student in db.session.get(Exam, 1).students}


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def test_reassigning_keeps_every_seat_when_no_seat_fits_a_student(staff):
    # one student wants a seat no room has, so no reassignment is possible
    student = Student.query.filter_by(exam_id=1).filter(Student.assignment == None).first()  # noqa: E711
    student.wants = {'no_such_attribute'}
    db.session.commit()
    before = seats()
    assert any(before.values())

    response = staff.post(ASSIGN_URL, data={'reassign_all': 'y'})

    assert response.status_code == 302
    assert seats() == before
    assert any('No seats were changed.' in message for message in flashes(staff))


def test_reassigning_keeps_every_seat_when_an_unexpected_error_happens(staff, monkeypatch):
    def database_error(exam):
        raise OperationalError('SELECT secret', {}, Exception('could not connect to db.internal'))
    monkeypatch.setattr(server.views, 'assign_students', database_error)
    before = seats()
    assert any(before.values())

    response = staff.post(ASSIGN_URL, data={'reassign_all': 'y'})

    assert response.status_code == 302
    assert seats() == before
    [message] = flashes(staff)
    assert message.startswith("Couldn't reassign seats due to an unexpected error (ref ")
    assert 'db.internal' not in message


def test_reassigning_seats_every_student_again(staff):
    response = staff.post(ASSIGN_URL, data={'reassign_all': 'y'})

    assert response.status_code == 302
    after = seats()
    assert all(after.values())
    assert SeatAssignment.query.count() == len(after)
    assert 'Successfully assigned 3 students.' in flashes(staff)


def test_assigning_without_reassigning_keeps_existing_seats(staff):
    before = seats()
    seated = {student_id: seat for student_id, seat in before.items() if seat}

    staff.post(ASSIGN_URL, data={'submit': 'y'})

    after = seats()
    assert all(after.values())
    assert {student_id: after[student_id] for student_id in seated} == seated


def test_deleting_all_assignments_still_deletes_them(staff):
    staff.post(ASSIGN_URL, data={'delete_all': 'y'})

    assert SeatAssignment.query.count() == 0
    assert 'Successfully deleted all assignments.' in flashes(staff)
