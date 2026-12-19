from server.services.core.assign import get_preference_from_student
from server.services.core.student import attr_to_room_id, room_id_to_attr
from server.services.csv import to_csv_str
from flask import url_for


def export_exam_student_info(exam) -> str:
    """
    Export exam student info to a CSV file.
    """
    # a fixed order, so columns stay put from one export to the next
    standard_headers = ['name', 'email', 'student id', 'bcourses id', 'session name',
                        'seat name', 'emailed', 'room id', 'seat id', 'public seat url']
    preference_headers = set()
    rows = []
    # one query for students + assignment + seat + room (every column below reads them)
    for student in exam.get_students(with_seat=True):
        row_dict = {
            'name': student.name,
            'email': student.email,
            'student id': student.sid,
            'bcourses id': student.canvas_id,
            'session name': student.assignment.seat.room.name_and_start_at_time_display() if student.assignment else None,
            'seat name': student.assignment.seat.display_name if student.assignment else None,
            'room id': student.assignment.seat.room.id if student.assignment else None,
            'seat id': student.assignment.seat.id if student.assignment else None,
            'emailed': str(student.assignment.emailed).lower() if student.assignment else None,
            'public seat url': url_for('views.student_single_seat', seat_id=student.assignment.seat.id, _external=True)
            if student.assignment else None,
        }
        prefs = get_preference_from_student(student)
        for attr in prefs.wants:
            row_dict[attr] = 'true'
            preference_headers.add(attr)
        for attr in prefs.avoids:
            row_dict[attr] = 'false'
            preference_headers.add(attr)
        for room_id_str in prefs.room_wants:
            attr = room_id_to_attr(room_id_str)
            row_dict[attr] = 'true'
            preference_headers.add(attr)
        for room_id_str in prefs.room_avoids:
            attr = room_id_to_attr(room_id_str)
            row_dict[attr] = 'false'
            preference_headers.add(attr)
        rows.append(row_dict)
    preference_headers = sorted(preference_headers - set(standard_headers), key=_preference_column_order)
    csv_str = to_csv_str(standard_headers + preference_headers, rows)
    return csv_str


def _preference_column_order(header):
    """
    Seat attributes first, alphabetically, then room columns by room id (room:2 before room:10).
    """
    room_id = attr_to_room_id(header)
    if room_id is None:
        return (0, header.lower(), 0, header)
    return (1, '', int(room_id) if room_id.isdigit() else 0, header)
