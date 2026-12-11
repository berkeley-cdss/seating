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
                        lambda exam, student, seat, ignore_restrictions, other_than=None: SeatAssignment(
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


@pytest.mark.parametrize('order', ['lower id first', 'higher id first'])
def test_importing_a_chain_of_moves_saves_them(exam, order):
    """B moves on from seat 2, then A takes seat 2: saved in that order, not in id order, so seat 2 is
    never held twice."""
    for student in exam.students:
        student.unassign()
    db.session.flush()
    a, b = sorted(exam.students, key=lambda student: student.id)[:2]
    if order == 'higher id first':
        a, b = b, a
    seat1, seat2, seat3 = exam.unassigned_seats[:3]
    for student, seat in [(a, seat1), (b, seat2)]:
        student.wants, student.avoids, student.room_wants, student.room_avoids = set(), set(), set(), set()
        student.assignment = SeatAssignment(seat=seat)
    db.session.commit()

    rows = [{'canvas id': student.canvas_id, 'email': student.email, 'name': student.name, 'seat id': str(seat.id)}
            for student, seat in [(b, seat3), (a, seat2)]]
    _, updated, invalid, _ = prepare_students(exam, ['canvas id', 'email', 'name', 'seat id'], rows)
    assert not invalid
    db.session.add_all(updated)
    db.session.commit()

    assert [row.seat_id for row in rows_of(a.id)] == [seat2.id]
    assert [row.seat_id for row in rows_of(b.id)] == [seat3.id]


def test_a_seated_student_whose_new_seat_was_taken_meanwhile_is_told_who_took_it(exam, seated, login_as, monkeypatch):
    """The rollback gives the student their old seat back, which mustn't be taken for the clash."""
    others = [student for student in exam.students if not student.assignment]
    taker, new_seat = others[0], free_seat(exam)
    taker.assignment = SeatAssignment(seat=new_seat)
    db.session.commit()
    old_seat_id, new_seat_id, taker_name = seated.assignment.seat_id, new_seat.id, taker.name
    monkeypatch.setattr(server.views, 'assign_single_student',
                        lambda exam, student, seat, ignore_restrictions, other_than=None: SeatAssignment(
                            student=student, seat=db.session.get(Seat, new_seat_id)))
    client = login_as(1)

    client.post(f'{EXAM_URL}/students/{seated.id}/assign/', data={'seat_id': '', 'submit': 'y'})

    assert flashes(client)[-1].endswith(f"that seat was just given to {taker_name}.")
    assert [row.seat_id for row in rows_of(seated.id)] == [old_seat_id]


def test_assigning_everyone_when_another_request_got_there_first_says_so(exam, seated, login_as, monkeypatch):
    # as a double-clicked "Assign" does: the seats this request picked were given out by the first click
    taken_seat_id = seated.assignment.seat_id
    other_id = next(student.id for student in exam.students if not student.assignment)
    monkeypatch.setattr(server.views, 'assign_students', lambda exam: [SeatAssignment(
        student=db.session.get(Student, other_id), seat=db.session.get(Seat, taken_seat_id))])
    client = login_as(1)

    response = client.post(f'{EXAM_URL}/students/assign/', data={'submit': 'y'})

    assert response.status_code == 302
    assert flashes(client)[-1].startswith('Seats were assigned by another request at the same time')
    assert rows_of(other_id) == []


def test_a_students_own_old_seat_is_no_clash(exam, seated):
    """A commit that failed for some other reason (say the new seat was deleted meanwhile) leaves only the
    student's old seat, put back by the rollback: that's an unexpected error, not a duplicate."""
    from server.views import _single_assignment_clash
    old_seat_id = seated.assignment.seat_id
    assert _single_assignment_clash(seated.id, free_seat(exam).id, old_seat_id) is None
    # but another seat of theirs is
    other_seat = free_seat(exam)
    seated.unassign()
    db.session.flush()
    seated.assignment = SeatAssignment(seat=other_seat)
    db.session.commit()
    assert _single_assignment_clash(seated.id, free_seat(exam).id, old_seat_id).seat_id == other_seat.id


def test_importing_a_student_listed_twice_who_loses_their_seat_then_gets_another(exam, seated):
    """The first row takes away a seat that no longer fits; the second gives the student a new one."""
    old_seat = seated.assignment.seat
    old_seat.attributes = {'righty'}
    new_seat = free_seat(exam, other_than={old_seat.id})
    db.session.commit()
    row = {'canvas id': seated.canvas_id, 'email': seated.email, 'name': seated.name, 'righty': 'false'}
    _, updated, invalid, _ = prepare_students(
        exam, ['canvas id', 'email', 'name', 'righty', 'seat id'],
        [{**row, 'seat id': ''}, {**row, 'seat id': str(new_seat.id)}],
        config=StudentImportConfig(revalidate_existing_assignments=True))
    assert not invalid
    db.session.add_all(updated)
    db.session.commit()

    assert [row.seat_id for row in rows_of(seated.id)] == [new_seat.id]


def test_a_random_seat_is_never_the_one_the_student_is_moving_out_of(exam, seated, login_as):
    # only their own seat and one other fit them
    old_seat, other_seat = seated.assignment.seat, free_seat(exam)
    old_seat.attributes, other_seat.attributes = {'special'}, {'special'}
    seated.wants = {'special'}
    db.session.commit()
    seat_id, student_id = old_seat.id, seated.id
    client = login_as(1)

    # so each time they move to the other one: by chance, half the time, if their own were a candidate
    for _ in range(6):
        client.post(f'{EXAM_URL}/students/{student_id}/assign/', data={'seat_id': '', 'submit': 'y'})
        [row] = rows_of(student_id)
        assert row.seat_id != seat_id
        seat_id = row.seat_id


def other_request(statement, **params):
    """Runs `statement` and commits it on a connection of its own, as another request would."""
    import sqlalchemy as sa
    with db.engine.begin() as connection:
        connection.execute(sa.text(statement), params)


# the delete of the seat another request already deleted matches no row, which SQLAlchemy warns about
@pytest.mark.filterwarnings('ignore:DELETE statement on table .seat_assignments. expected to delete')
@pytest.mark.parametrize('meanwhile', ['unseated', 'moved'])
def test_a_seat_changed_by_another_request_before_this_one_frees_it(exam, seated, login_as, monkeypatch, meanwhile):
    """Unseated meanwhile, the student gets the new seat; given another seat meanwhile, they keep it
    and staff are told."""
    student_id, name = seated.id, seated.name
    moved_to = free_seat(exam)
    moved_to_id, moved_to_name = moved_to.id, moved_to.display_name
    new_seat_id = free_seat(exam, other_than={moved_to_id}).id
    unassign = Student.unassign

    def changed_first(student):
        other_request('DELETE FROM seat_assignments WHERE student_id = :s', s=student_id)
        if meanwhile == 'moved':
            other_request('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (:s, :t, 0)',
                          s=student_id, t=moved_to_id)
        unassign(student)
    monkeypatch.setattr(Student, 'unassign', changed_first)
    client = login_as(1)

    response = client.post(f'{EXAM_URL}/students/{student_id}/assign/',
                           data={'seat_id': str(new_seat_id), 'submit': 'y'})

    assert response.status_code == 302
    if meanwhile == 'moved':
        assert flashes(client)[-1] == f"Couldn't assign {name}: they were just given seat {moved_to_name}."
        assert [row.seat_id for row in rows_of(student_id)] == [moved_to_id]
    else:
        assert flashes(client)[-1] == f"Successfully assigned {name}."
        assert [row.seat_id for row in rows_of(student_id)] == [new_seat_id]


def test_a_reassignment_that_clashes_keeps_everyones_seat(exam, seated, login_as, monkeypatch):
    before = {student.id: student.assignment.seat_id if student.assignment else None for student in exam.students}
    first, second = [student.id for student in exam.students][:2]
    seat_id = free_seat(exam).id
    # two of the new seats are the same seat, which the database refuses, as it does when another
    # request's seats are saved first (by ids: as objects, the second would replace the first)
    monkeypatch.setattr(server.views, 'assign_students', lambda exam: [
        SeatAssignment(student_id=first, seat_id=seat_id), SeatAssignment(student_id=second, seat_id=seat_id)])
    client = login_as(1)

    response = client.post(f'{EXAM_URL}/students/assign/', data={'reassign_all': 'y'})

    assert response.status_code == 302
    assert flashes(client)[-1].startswith('Seats were changed by another request at the same time, so nothing')
    db.session.expire_all()
    assert {student.id: student.assignment.seat_id if student.assignment else None
            for student in db.session.get(Exam, 1).students} == before
