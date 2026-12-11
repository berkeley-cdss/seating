"""
A seat has at most one student, and a student at most one seat: the database refuses anything else,
and the ways of moving a student to another seat delete their old assignment first.
"""
import pytest
from sqlalchemy.exc import IntegrityError

import server.views
from server.models import db, Exam, Seat, SeatAssignment, Student
from server.services.core.assign import assign_single_student
from server.services.core.student import StudentImportConfig, prepare_students

EXAM_URL = '/offerings/1234567/exams/midterm1'

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False)


@pytest.fixture
def exam(seeded_db):
    return db.session.get(Exam, 1)


@pytest.fixture
def seated(exam):
    """A seated student of the exam, with no preferences, so any seat fits them."""
    student = next(student for student in exam.students if student.assignment)
    student.wants, student.avoids, student.room_wants, student.room_avoids = set(), set(), set(), set()
    db.session.commit()
    return student


def free_seat(exam, other_than=()):
    return next(seat for seat in exam.unassigned_seats if seat.id not in other_than)


def rows_of(student_id):
    db.session.expire_all()
    return SeatAssignment.query.filter_by(student_id=student_id).all()


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def test_a_seat_cannot_have_two_students(exam, seated):
    other = next(student for student in exam.students if not student.assignment)
    db.session.add(SeatAssignment(student=other, seat=seated.assignment.seat))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_a_student_cannot_have_two_seats(exam, seated):
    db.session.add(SeatAssignment(student_id=seated.id, seat_id=free_seat(exam).id))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_importing_a_new_seat_for_a_seated_student_moves_them(exam, seated):
    seat = free_seat(exam)
    _, updated, invalid, _ = prepare_students(
        exam, ['canvas id', 'email', 'name', 'seat id'],
        [{'canvas id': seated.canvas_id, 'email': seated.email, 'name': seated.name, 'seat id': str(seat.id)}])
    assert not invalid
    db.session.add_all(updated)
    db.session.commit()

    assert [row.seat_id for row in rows_of(seated.id)] == [seat.id]


def test_importing_preferences_the_seat_no_longer_fits_unseats_the_student(exam, seated):
    seat = seated.assignment.seat
    seat.attributes = {'righty'}
    db.session.commit()
    _, updated, invalid, _ = prepare_students(
        exam, ['canvas id', 'email', 'name', 'righty'],
        [{'canvas id': seated.canvas_id, 'email': seated.email, 'name': seated.name, 'righty': 'false'}],
        config=StudentImportConfig(revalidate_existing_assignments=True))
    assert not invalid
    db.session.add_all(updated)
    db.session.commit()

    assert rows_of(seated.id) == []


def test_assigning_a_seated_student_another_seat_moves_them(exam, seated, login_as):
    seat = free_seat(exam)
    url = f'{EXAM_URL}/students/{seated.id}/assign/'

    response = login_as(1).post(url, data={'seat_id': str(seat.id), 'submit': 'y'})

    assert response.status_code == 302
    assert [row.seat_id for row in rows_of(seated.id)] == [seat.id]


def test_a_seat_taken_meanwhile_is_reported(exam, seated, login_as, monkeypatch):
    # another request gave the seat away after this one checked it was free
    taken_by = seated.name
    other = next(student for student in exam.students if not student.assignment)
    taken_seat_id = seated.assignment.seat_id
    monkeypatch.setattr(server.views, 'assign_single_student',
                        lambda exam, student, seat, ignore_restrictions: SeatAssignment(
                            student=student, seat=db.session.get(Seat, taken_seat_id)))
    client = login_as(1)

    response = client.post(f'{EXAM_URL}/students/{other.id}/assign/', data={'seat_id': '', 'submit': 'y'})

    assert response.status_code == 302
    assert rows_of(other.id) == []
    assert f"that seat was just given to {taken_by}." in flashes(client)[-1]


def test_assign_single_student_still_refuses_a_taken_seat(exam, seated):
    other = db.session.get(Student, next(s.id for s in exam.students if not s.assignment))
    with pytest.raises(Exception, match='Seat override failed'):
        assign_single_student(exam, other, seated.assignment.seat)
