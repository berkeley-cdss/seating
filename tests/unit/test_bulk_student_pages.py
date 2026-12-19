"""
The pages that delete or edit many students at once, by email or all of the exam's.
The seed exam has Jimmy Xu (seated in seat 1), Sharon Lovera and Lavender Angela.
"""
import re

from server.models import db, SeatAssignment, Student

EXAM_URL = '/offerings/1234567/exams/midterm1'
DELETE_URL = f'{EXAM_URL}/students/delete/'
EDIT_URL = f'{EXAM_URL}/students/edit'


def _submit(client, url, data):
    """Submits the form on the page at `url`, with its CSRF token."""
    page = client.get(url).get_data(as_text=True)
    csrf_token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    return client.post(url, data={'csrf_token': csrf_token, 'submit': 'y', **data})


def _jimmy():
    return Student.query.filter_by(exam_id=1, canvas_id='234567').one()


def test_deleting_a_seated_student_frees_their_seat(seeded_db, login_as):
    jimmy = _jimmy()
    email, seat_id = jimmy.email, jimmy.assignment.seat_id
    response = _submit(login_as(1), DELETE_URL, {'emails': email})
    assert response.status_code == 200
    db.session.expire_all()
    assert Student.query.filter_by(exam_id=1, email=email).first() is None
    # the test database is SQLite without foreign keys, so only the session's cascade removes it
    assert SeatAssignment.query.filter_by(seat_id=seat_id).first() is None


def test_deleting_all_students_frees_every_seat(seeded_db, login_as):
    response = _submit(login_as(1), DELETE_URL, {'use_all_emails': 'y'})
    assert response.status_code == 200
    db.session.expire_all()
    assert Student.query.filter_by(exam_id=1).count() == 0
    assert SeatAssignment.query.count() == 0


def test_deleting_lists_emails_no_student_has(seeded_db, login_as):
    page = _submit(login_as(1), DELETE_URL, {'emails': 'nobody@berkeley.edu'}).get_data(as_text=True)
    assert 'nobody@berkeley.edu' in page
    assert Student.query.filter_by(exam_id=1).count() == 3


def test_an_empty_delete_says_so(seeded_db, login_as):
    response = _submit(login_as(1), DELETE_URL, {'emails': ''})
    assert response.status_code == 200
    assert 'Enter the emails of the students to delete.' in response.get_data(as_text=True)
    assert Student.query.filter_by(exam_id=1).count() == 3


def test_an_empty_edit_says_so(seeded_db, login_as):
    response = _submit(login_as(1), EDIT_URL, {'emails': '', 'wants': 'a', 'avoids': ''})
    assert response.status_code == 200
    assert 'Enter the emails of the students to edit.' in response.get_data(as_text=True)


def test_editing_redirects_and_unseats_whose_preferences_changed(seeded_db, login_as):
    client = login_as(1)
    jimmy = _jimmy()
    email, seat_id = jimmy.email, jimmy.assignment.seat_id
    response = _submit(client, EDIT_URL, {'emails': f'{email},nobody@berkeley.edu', 'wants': 'left', 'avoids': ''})
    # a redirect, so refreshing the page doesn't submit the edit again
    assert response.status_code == 302
    assert response.headers['Location'].endswith(f'{EXAM_URL}/students/')
    page = client.get(response.headers['Location']).get_data(as_text=True)
    assert f'Updated 1 students: {email}' in page
    assert 'No student has these emails: nobody@berkeley.edu' in page
    db.session.expire_all()
    jimmy = _jimmy()
    assert jimmy.wants == {'left'}
    assert jimmy.assignment is None
    assert SeatAssignment.query.filter_by(seat_id=seat_id).first() is None


def test_editing_keeps_the_seat_of_who_is_unchanged(seeded_db, login_as):
    jimmy = _jimmy()
    response = _submit(login_as(1), EDIT_URL, {
        'emails': jimmy.email, 'wants': ','.join(sorted(jimmy.wants)), 'avoids': ','.join(sorted(jimmy.avoids)),
        'room_wants': sorted(jimmy.room_wants), 'room_avoids': sorted(jimmy.room_avoids)})
    assert response.status_code == 302
    db.session.expire_all()
    assert _jimmy().assignment is not None


def test_deleting_takes_one_email_per_line(seeded_db, login_as):
    sharon, lavender = 'sharon@berkeley.edu', 'angelaz8@berkeley.edu'
    response = _submit(login_as(1), DELETE_URL, {'emails': f'{sharon}\r\n{lavender}\r\n'})
    assert response.status_code == 200
    db.session.expire_all()
    assert Student.query.filter(Student.exam_id == 1, Student.email.in_([sharon, lavender])).count() == 0
    assert Student.query.filter_by(exam_id=1).count() == 1


def test_editing_takes_one_email_per_line(seeded_db, login_as):
    client = login_as(1)
    response = _submit(client, EDIT_URL, {'emails': 'sharon@berkeley.edu\r\nANGELAZ8@berkeley.edu',
                                          'wants': 'aisle', 'avoids': ''})
    page = client.get(response.headers['Location']).get_data(as_text=True)
    assert 'Updated 2 students: angelaz8@berkeley.edu, sharon@berkeley.edu' in page
    assert 'No student has these emails' not in page
