"""
Ordinary CSVs that used to crash the student import with "an unexpected error": a row with fewer
cells than the header (a spreadsheet often leaves off trailing blank cells), a row with more, and a
seat id that isn't a number. Short rows read as blank cells, extra cells are dropped, and a row with
a bad seat id is skipped, with the reason, leaving the student as they were.
"""
import html
import io
import re

import pytest

from server.models import db, Exam, Student
from server.services.csv import parse_csv_str

EXAM_URL = '/offerings/1234567/exams/midterm1'
IMPORT_URL = f'{EXAM_URL}/students/import/'
OPTIONS = {
    'revalidate_existing_assignments': 'y', 'assignment_import_strategy': 'revalidate',
    'updated_student_info_import_strategy': 'merge', 'updated_preference_import_strategy': 'merge',
    'new_student_import_strategy': 'append', 'missing_student_import_strategy': 'ignore',
}


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def _import(client, text):
    page = client.get(IMPORT_URL).get_data(as_text=True)
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    form = {'csrf_token': token, **OPTIONS, 'file': (io.BytesIO(text.encode('utf-8')), 'roster.csv')}
    response = client.post(IMPORT_URL, data=form, content_type='multipart/form-data', follow_redirects=True)
    return [html.unescape(' '.join(m.split())) for m in
            re.findall(r'<span class="alert-message">(.*?)</span>', response.get_data(as_text=True), re.S)]


def _student(canvas_id):
    db.session.expire_all()
    return Student.query.filter_by(exam_id=1, canvas_id=canvas_id).one_or_none()


def test_short_and_long_rows_parse_as_strings():
    headers, rows = parse_csv_str('a,b,c\n1\n1,2,3,4,5\n')
    assert headers == ['a', 'b', 'c']
    assert rows == [{'a': '1', 'b': '', 'c': ''}, {'a': '1', 'b': '2', 'c': '3'}]


def test_row_with_fewer_cells_than_the_header(staff):
    messages = _import(staff, 'canvas id,email,name,lefty,seat id\n777777,new@berkeley.edu,New Student\n')
    assert 'Import done. 1 new students' in messages[0]
    assert _student('777777').wants == set()


def test_row_with_more_cells_than_the_header(staff):
    messages = _import(staff, 'canvas id,email,name,lefty\n777777,new@berkeley.edu,New Student,true,extra,true\n')
    assert 'Import done. 1 new students' in messages[0]
    assert _student('777777').wants == {'lefty'}


def test_text_seat_id_skips_the_row_and_leaves_the_student_alone(staff):
    existing = db.session.get(Exam, 1).students[0]
    canvas_id, name, wants = existing.canvas_id, existing.name, set(existing.wants)
    messages = _import(staff, 'canvas id,email,name,lefty,seat id\n'
                              f'{canvas_id},{existing.email},Changed Name,true,B12\n'
                              '777777,new@berkeley.edu,New Student,,\n')
    assert 'Import done. 1 new students' in messages[0]
    assert any("seat id B12 isn't a number" in message for message in messages)
    student = _student(canvas_id)
    assert (student.name, student.wants) == (name, wants)
    assert _student('777777') is not None


def test_seat_id_a_spreadsheet_kept_as_a_number(seeded_db):
    from server.services.core.student import prepare_students
    exam = db.session.get(Exam, 1)
    seat = exam.get_seats()[0]
    new, _, invalid, _ = prepare_students(
        exam, ['canvas id', 'email', 'name', 'seat id'],
        [{'canvas id': '777777', 'email': 'new@berkeley.edu', 'name': 'New', 'seat id': f'{seat.id}.0'}])
    assert not invalid
    assert new[0].assignment.seat is seat


def test_removing_missing_students_keeps_a_student_whose_row_was_skipped(seeded_db):
    from server.services.core.student import StudentImportConfig, prepare_students
    from server.typings.enum import MissingRowImportStrategy
    exam = db.session.get(Exam, 1)
    kept, *others = exam.students
    _, _, invalid, to_remove = prepare_students(
        exam, ['canvas id', 'email', 'name', 'seat id'],
        [{'canvas id': kept.canvas_id, 'email': kept.email, 'name': kept.name, 'seat id': 'B12'}],
        config=StudentImportConfig(missing_student_import_strategy=MissingRowImportStrategy.DELETE))
    assert len(invalid) == 1
    assert sorted(to_remove) == sorted(student.id for student in others)


def test_blank_seat_id_falls_back_to_room_and_seat_name_not_the_assignment_column(seeded_db):
    from server.services.core.student import prepare_students
    exam = db.session.get(Exam, 1)
    seat = next(seat for seat in exam.get_seats() if seat.name and not seat.assignment)
    new, _, invalid, _ = prepare_students(
        exam, ['canvas id', 'email', 'name', 'seat id', 'assignment', 'room name', 'seat name'],
        [{'canvas id': '777777', 'email': 'new@berkeley.edu', 'name': 'New', 'seat id': '',
          'assignment': 'B12', 'room name': seat.room.name_and_start_at_time_display(), 'seat name': seat.name}])
    assert not invalid
    assert new[0].assignment.seat is seat
