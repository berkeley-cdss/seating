"""
The student export's columns come out in the same order every time: the standard columns first,
then seat attributes alphabetically, then room columns by room id.
"""
import csv
import io

from server.models import db, Exam, Student
from server.services.core.export import export_exam_student_info

STANDARD = ['name', 'email', 'student id', 'bcourses id', 'session name',
            'seat name', 'emailed', 'room id', 'seat id', 'public seat url']


def _header(app):
    with app.test_request_context():
        exam = db.session.get(Exam, 1)
        return next(csv.reader(io.StringIO(export_exam_student_info(exam))))


def test_columns_are_in_a_fixed_order(seeded_db, app):
    for student in db.session.get(Exam, 1).students:
        student.wants, student.avoids, student.room_wants, student.room_avoids = set(), set(), set(), set()
    first, second = db.session.get(Student, 1), db.session.get(Student, 2)
    first.wants, first.avoids = {'lefty', 'Aisle'}, set()
    first.room_wants, first.room_avoids = {'10'}, set()
    second.wants, second.avoids = set(), {'broken'}
    second.room_wants, second.room_avoids = set(), {'2'}
    db.session.commit()

    assert _header(app) == STANDARD + ['Aisle', 'broken', 'lefty', 'room:2', 'room:10']


def test_a_preference_named_like_a_standard_column_is_not_repeated(seeded_db, app):
    student = db.session.get(Student, 1)
    student.wants = {'email'}
    db.session.commit()

    header = _header(app)
    assert header.count('email') == 1
