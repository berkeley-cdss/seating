import re

from markupsafe import Markup
from sqlalchemy import inspect as sa_inspect

from server.services.core.assign import get_preference_from_student, is_seat_valid_for_preference
from server.services.csv import from_csv_safe
from server.typings.enum import AssignmentImportStrategy, \
    MissingRowImportStrategy, NewRowImportStrategy, UpdatedRowImportStrategy
from server.typings.exception import DataValidationError
from server.models import Seat, SeatAssignment, Student, db


SPECIAL_HEADERS = ['email', 'name', 'bcourses id', 'canvas id', 'student id', 'emailed', 'seat id', 'assignment',
                   'session name', 'room name', 'seat name', 'public seat url']


class StudentImportConfig:
    """
    How an import treats the students it matches, adds and leaves out. Each strategy may be given as
    its enum or as its value: the import form's choices arrive as strings ('delete', 'merge', ...),
    which never compare equal to the enums, so every choice made on the page used to be ignored.
    """

    def __init__(self, *, revalidate_existing_assignments=True,
                 assignment_import_strategy: AssignmentImportStrategy = AssignmentImportStrategy.REVALIDATE,
                 updated_student_info_import_strategy: UpdatedRowImportStrategy = UpdatedRowImportStrategy.MERGE,
                 updated_preference_import_strategy: UpdatedRowImportStrategy = UpdatedRowImportStrategy.MERGE,
                 new_student_import_strategy: NewRowImportStrategy = NewRowImportStrategy.APPEND,
                 missing_student_import_strategy: MissingRowImportStrategy = MissingRowImportStrategy.IGNORE
                 ):
        self.revalidate_existing_assignments = bool(revalidate_existing_assignments)
        self.assignment_import_strategy = AssignmentImportStrategy(assignment_import_strategy)
        self.updated_preference_import_strategy = UpdatedRowImportStrategy(updated_preference_import_strategy)
        self.updated_student_info_import_strategy = UpdatedRowImportStrategy(updated_student_info_import_strategy)
        self.new_student_import_strategy = NewRowImportStrategy(new_student_import_strategy)
        self.missing_student_import_strategy = MissingRowImportStrategy(missing_student_import_strategy)


def room_id_to_attr(room_id: int):
    return f'room:{str(room_id)}'


def attr_to_room_id(attr: str) -> None | str:
    if not is_room_attr(attr):
        return None
    return attr[5:]


def normalize_id(value) -> str | None:
    """
    Clean up a canvas id or student id read from a spreadsheet, so it matches the stored one:
    drop surrounding whitespace, and the '.0' a spreadsheet adds when it keeps the id as a
    number (234567.0). Returns None when there is no id.
    """
    if value is None:
        return None
    value = re.sub(r'^(\d+)\.0+$', r'\1', str(value).strip())
    return value or None


class InvalidRow:
    """
    A spreadsheet row the import skipped: which row it is (counting the header as row 1),
    who it is about, as far as the row says, and why it was skipped.
    """

    def __init__(self, number, reason, *, name=None, email=None, canvas_id=None, sid=None):
        self.number = number
        self.reason = reason
        self.who = ', '.join(part for part in [
            name, email,
            f'bCourses ID {canvas_id}' if canvas_id else None,
            f'student ID {sid}' if sid else None,
        ] if part) or 'no name, email or IDs'

    def __str__(self):
        return f'Row {self.number} ({self.who}): {self.reason}'


def describe_invalid_rows(invalid_rows, limit=10):
    """
    A message listing the skipped rows and why, for staff to fix the spreadsheet. The rows come
    from an uploaded file, so each is escaped, and the message is Markup so that templates
    which autoescape do not escape it a second time.
    """
    count = len(invalid_rows)
    lines = [Markup(f"Skipped {count} {'row' if count == 1 else 'rows'}:")]
    lines += [Markup('- {}').format(str(row)) for row in invalid_rows[:limit]]
    if count > limit:
        lines.append(Markup(f'- and {count - limit} more'))
    return Markup('\n').join(lines)


class StudentMatcher:
    """
    Finds the student a spreadsheet row is about: by canvas id, falling back to student id,
    then email (ignoring case). It knows the exam's students and the ones of rows seen so far,
    so a student listed on several rows is not created twice.
    """

    def __init__(self, students):
        self.by_canvas_id, self.by_sid, self.by_email = {}, {}, {}
        self.listed = set()
        for student in students:
            self.add(student)

    def add(self, student):
        self.by_canvas_id[str(student.canvas_id)] = student
        if normalize_id(student.sid):
            self.by_sid.setdefault(normalize_id(student.sid), student)
        if student.email:
            self.by_email.setdefault(student.email.strip().lower(), student)

    def find(self, canvas_id, sid, email):
        """
        Returns the matching student or None, and if the row cannot be imported, why: it is someone
        we know by student id or email, but with another canvas id, or it has no canvas id and
        matches no one.
        """
        student = self.by_canvas_id.get(canvas_id) if canvas_id else None
        if student:
            return student, None
        by_sid = self.by_sid.get(sid) if sid else None
        by_email = self.by_email.get(email.lower()) if email else None
        student, matched_on = (by_sid, 'student ID') if by_sid else (by_email, 'email')
        if student and canvas_id:
            # we cannot tell which canvas id is right, and creating another student would duplicate them
            return None, (f'its {matched_on} belongs to {student.name} (bCourses ID {student.canvas_id}), '
                          f'who has a different bCourses ID')
        if not student and not canvas_id:
            if sid or email:
                return None, 'no bCourses ID, and no student has its student ID or email'
            return None, 'no bCourses ID, student ID or email'
        return student, None

    def first_listing(self, student):
        """Whether this is the first row for `student`, so it goes into the result lists once."""
        if id(student) in self.listed:
            return False
        self.listed.add(id(student))
        return True


def canvas_id_problem(canvas_id: str) -> str | None:
    """
    Why `canvas_id`, cleaned up by normalize_id, cannot be a Canvas id, or None if it can. Canvas ids
    are whole numbers, and a student is found on logging in by their Canvas id, so a student stored
    with anything else could never find their seat.
    """
    if re.fullmatch(r'[0-9]+', canvas_id):
        return None
    if re.fullmatch(r'[0-9]+(\.[0-9]+)?[eE][+-]?[0-9]+', canvas_id):
        return (f'bCourses ID {canvas_id} is in scientific notation, which a spreadsheet uses for long numbers '
                f'and which loses their last digits: format the column as text and export again')
    return f'bCourses ID {canvas_id} is not a number'


def is_normal_attr(attr: str):
    return not is_room_attr(attr) and attr not in SPECIAL_HEADERS


def is_room_attr(attr: str):
    return attr.startswith('room:') and attr not in SPECIAL_HEADERS


def _give_seat(student, seat, emailed):
    """
    Seats the student in `seat`. A student who already has a saved assignment has that row moved to
    the new seat: a new row would be inserted before the old one is deleted, and the database allows
    each student one assignment.

    The move is flushed at once (and rolled back with the import if it fails), so moves reach the
    database in row order. A seat is only taken once it's free, so in that order no seat is ever
    held twice; a flush of them all would send them in id order, which can put a student in a seat
    before the student moving out of it has gone (B from seat 2 to 3, then A from 1 to 2).
    """
    assignment = student.assignment
    if assignment is not None and sa_inspect(assignment).persistent:
        assignment.seat = seat
        assignment.emailed = emailed
        # only this row: new students' assignments are saved with them
        db.session.flush([assignment])
    else:
        student.assignment = SeatAssignment(seat=seat, emailed=emailed)


def prepare_students(exam, headers, rows, *, config: StudentImportConfig = StudentImportConfig()):  # noqa: C901
    """
    Prepare a list of students from the spreadsheet data, for the given exam.
    """
    if 'email' not in headers:
        raise DataValidationError('Missing "email" column')
    elif 'name' not in headers:
        raise DataValidationError('Missing "name" column')
    elif 'bcourses id' not in headers and 'canvas id' not in headers:
        raise DataValidationError('Missing "bcourses id" column')

    new_students = []
    updated_students = []
    invalid_students = []
    students_ids_to_remove = []
    new_assignment_ids = set()
    # existing students a row names, even one that's skipped: a skipped row's student isn't missing, so
    # removing missing students must leave them alone
    named_student_ids = set()
    exam_room_ids = {str(room.id) for room in exam.rooms}

    # Load everything the per-row logic looks up once, up front, instead of
    # 1 student query + 1 assignment query + 1-2 seat queries for every row.
    existing_students_by_canvas_id = {
        str(student.canvas_id): student for student in exam.get_students(with_seat=True)}
    matcher = StudentMatcher(existing_students_by_canvas_id.values())
    exam_seats = exam.get_seats() if config.assignment_import_strategy != AssignmentImportStrategy.IGNORE else []
    seats_by_id = {seat.id: seat for seat in exam_seats}
    seats_by_room_and_name = {}
    for seat in exam_seats:
        seats_by_room_and_name.setdefault((seat.room_id, seat.name), []).append(seat)
    rooms_by_display_name = {}
    for room in exam.rooms:
        rooms_by_display_name.setdefault(room.name_and_start_at_time_display(), room)

    for row_number, row in enumerate(rows, start=2):
        # an export (to_csv_str) put an apostrophe before cells a spreadsheet would run as formulas
        row = {from_csv_safe(key): from_csv_safe(value) for key, value in row.items()}
        canvas_id = normalize_id(row.pop('bcourses id', row.pop('canvas id', None)))
        sid = normalize_id(row.pop('student id', None))
        email = (row.pop('email', None) or '').strip() or None
        name = row.pop('name', None)

        def invalid(reason):
            invalid_students.append(InvalidRow(row_number, reason, name=name, email=email, canvas_id=canvas_id, sid=sid))

        problem = canvas_id and canvas_id_problem(canvas_id)
        if not problem:
            student, problem = matcher.find(canvas_id, sid, email)
        if problem:
            invalid(problem)
            continue
        is_new = not student
        if not is_new:
            named_student_ids.add(student.id)
        if is_new:
            student = Student(exam_id=exam.id, canvas_id=canvas_id)
            if config.new_student_import_strategy == NewRowImportStrategy.IGNORE:
                invalid('new student, and the import is set to ignore new students')
                continue

        # work out the row's info and preferences first, and change the student only once the row is
        # known to be valid: a skipped row must leave an existing student as it was. The update
        # strategies are about existing students; a new student always takes the row's values.
        changes = {}
        info_strategy = config.updated_student_info_import_strategy
        if is_new or info_strategy != UpdatedRowImportStrategy.IGNORE:
            overwrite = not is_new and info_strategy == UpdatedRowImportStrategy.OVERWRITE
            changes.update(name=name if overwrite else (name or student.name),
                           email=email if overwrite else (email or student.email),
                           sid=sid if overwrite else (sid or student.sid))
            missing = [field for field in ('name', 'email') if not changes[field]]
            if missing:
                invalid(f"no {' or '.join(missing)}")
                continue

        # parse out preferences: wants and avoids should be mutually exclusive
        pref_strategy = config.updated_preference_import_strategy
        if is_new or pref_strategy != UpdatedRowImportStrategy.IGNORE:
            merge = not is_new and pref_strategy == UpdatedRowImportStrategy.MERGE

            def preference(new, old):
                return (old | new) if merge else new

            changes.update(
                wants=preference({k.lower() for k, v in row.items() if is_normal_attr(k) and v.lower() == 'true'},
                                 student.wants),
                avoids=preference({k.lower() for k, v in row.items() if is_normal_attr(k) and v.lower() == 'false'},
                                  student.avoids),
                # room preferences may only reference rooms of this exam: a CSV exported from another exam
                # carries that exam's room ids, and merging keeps ids of rooms deleted since, so filter
                # after merging to drop both
                room_wants=preference(
                    {attr_to_room_id(k) for k, v in row.items() if is_room_attr(k) and v.lower() == 'true'},
                    student.room_wants) & exam_room_ids,
                room_avoids=preference(
                    {attr_to_room_id(k) for k, v in row.items() if is_room_attr(k) and v.lower() == 'false'},
                    student.room_avoids) & exam_room_ids,
            )
            both = sorted(changes['wants'] & changes['avoids']) + [
                room.name_and_start_at_time_display()
                for room in exam.get_rooms(changes['room_wants'] & changes['room_avoids'])]
            if both:
                invalid(f"both wants and avoids {', '.join(both)}")
                continue

        # the seat id is checked before the student is changed, for the same reason: a row whose seat id
        # isn't a number (B12, say, a seat's name rather than its id) is skipped
        seat_id = None
        if config.assignment_import_strategy != AssignmentImportStrategy.IGNORE:
            # an old export's "assignment" column is the seat id, read only when there's no "seat id" column
            assignment_cell = row.pop('assignment', None)
            seat_id_cell = normalize_id(row.pop('seat id') if 'seat id' in row else assignment_cell)
            if seat_id_cell is not None:
                if not seat_id_cell.isdecimal():
                    invalid(f"seat id {seat_id_cell} isn't a number")
                    continue
                seat_id = int(seat_id_cell)

        for field, value in changes.items():
            setattr(student, field, value)
        emailed = row.pop('emailed', 'false')

        # revalidate existing assignments: a seat that no longer fits is taken away below, unless the
        # row gives the student another one
        new_preference = get_preference_from_student(student)
        unseat_from = None
        if config.revalidate_existing_assignments and student.assignment \
                and not is_seat_valid_for_preference(student.assignment.seat, new_preference):
            unseat_from = student.assignment.seat

        # some rows have already have a prev seat, or have seat assignment specified, try use that if that is valid
        # try to match id first, then match name
        if config.assignment_import_strategy != AssignmentImportStrategy.IGNORE:
            ignore_restrictions_for_new = config.assignment_import_strategy == AssignmentImportStrategy.FORCE
            if seat_id is not None:
                # only this exam's seats are in the map, so a seat from another exam is simply not found
                seat = seats_by_id.get(seat_id)
                if seat and not seat.assignment \
                        and (ignore_restrictions_for_new or is_seat_valid_for_preference(seat, new_preference)) \
                        and seat_id not in new_assignment_ids:
                    new_assignment_ids.add(seat_id)
                    _give_seat(student, seat, emailed == 'true')
            else:
                room_name = row.pop('session name', row.pop('room name', None))
                seat_name = row.pop('seat name', None)
                if room_name and seat_name:
                    room_inferred = rooms_by_display_name.get(room_name)
                    seats_inferred: list[Seat] = []
                    if room_inferred:
                        seats_inferred.extend(seats_by_room_and_name.get((room_inferred.id, seat_name), []))
                        if not seats_inferred and 'Movable Seat' in seat_name:
                            seats_inferred.extend(seats_by_room_and_name.get((room_inferred.id, None), []))
                    for seat in seats_inferred:
                        if not seat.assignment \
                                and (ignore_restrictions_for_new or is_seat_valid_for_preference(seat, new_preference))\
                                and seat.id not in new_assignment_ids:
                            new_assignment_ids.add(seat.id)
                            _give_seat(student, seat, emailed == 'true')
                            break
        if unseat_from is not None and student.assignment.seat is unseat_from:
            old = student.assignment
            student.unassign()
            # deleted now, not at the commit: a later row for the same student may give them another
            # seat, whose row a flush would insert before deleting this one
            if old in db.session.deleted:
                # with the student, whose changes still name the deleted row until they're saved too
                db.session.flush([old, student])
                # the seat still points at the deleted row: read it again, now free
                db.session.expire(unseat_from, ['assignment'])

        matcher.add(student)
        if not matcher.first_listing(student):
            continue
        if is_new:
            new_students.append(student)
        else:
            updated_students.append(student)

    if config.missing_student_import_strategy == MissingRowImportStrategy.DELETE:
        for student in existing_students_by_canvas_id.values():
            if student.id not in named_student_ids:
                students_ids_to_remove.append(student.id)

    return new_students, updated_students, invalid_students, students_ids_to_remove
