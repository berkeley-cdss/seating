"""One assignment per seat and per student.

Revision ID: 0002_unique_seat_assignments
Revises: 0001_baseline
Create Date: 2026-12-10 12:00:00.000000

seat_assignments' primary key is (student_id, seat_id), which let two requests (a double-clicked
"Assign", or two staff at once) give one seat to two students, or one student two seats. Its
indexes on seat_id and student_id become unique.

A database may already hold such duplicates. The upgrade keeps as many students seated as it can: every
assignment that clashes with none, then as many as possible of those students were emailed about
(which it never gives up for one they weren't), then as many as possible of the rest. It deletes the
others and logs how many, so the students left without a seat can be assigned again.
"""
import logging

from alembic import context, op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0002_unique_seat_assignments'
down_revision = '0001_baseline'
branch_labels = None
depends_on = None

logger = logging.getLogger('alembic.runtime.migration')

COLUMNS = ('seat_id', 'student_id')


def _lock():
    """
    Keeps other connections from writing assignments until the migration commits, so none can add a
    duplicate between the deletes and the unique indexes. Postgres runs the whole migration in one
    transaction; SQLite allows one writer anyway.
    """
    if op.get_context().dialect.name == 'postgresql':
        op.execute('LOCK TABLE seat_assignments IN SHARE ROW EXCLUSIVE MODE')


def _match(rows, students, seats):
    """
    A largest set of `rows` (student_id, seat_id) with no student and no seat twice, leaving out the
    students and seats in `students` and `seats`. By augmenting paths (Kuhn's algorithm), so a row is
    only ever given up for two that seat more students; students and seats in id order, so it's the
    same each time. The search keeps its own stack: a path can pass through thousands of students,
    as after a double-clicked "Reassign all", deeper than Python's recursion limit.
    """
    options = {}
    for student_id, seat_id in sorted(rows):
        if student_id not in students and seat_id not in seats:
            options.setdefault(student_id, []).append(seat_id)
    holder = {}  # seat -> student

    for start in options:
        tried = set()
        # each entry: a student on the path, the next of their seats to try, and the seat that led to them
        stack = [[start, 0, None]]
        while stack:
            entry = stack[-1]
            student_id, i, _ = entry
            if i == len(options[student_id]):
                stack.pop()
                continue
            entry[1] += 1
            seat_id = options[student_id][i]
            if seat_id in tried:
                continue
            tried.add(seat_id)
            if seat_id in holder:
                # try moving the seat's student to another of theirs
                stack.append([holder[seat_id], 0, seat_id])
                continue
            # a free seat: the last student on the path takes it, and each before them the seat the
            # next one held
            for path_student, _, came_from in reversed(stack):
                holder[seat_id] = path_student
                seat_id = came_from
            break
    return {(student_id, seat_id) for seat_id, student_id in holder.items()}


def _delete_duplicates():
    """Deletes assignments until each seat and each student has at most one, and returns how many."""
    bind = op.get_bind()
    table = sa.table('seat_assignments', sa.column('student_id'), sa.column('seat_id'), sa.column('emailed'))
    rows = [(row.student_id, row.seat_id, bool(row.emailed)) for row in bind.execute(
        sa.select(table.c.student_id, table.c.seat_id, table.c.emailed))]
    seats_of, students_of = {}, {}
    for student_id, seat_id, _ in rows:
        seats_of.setdefault(student_id, set()).add(seat_id)
        students_of.setdefault(seat_id, set()).add(student_id)
    # almost every row clashes with none: keep those, and match only the rest
    keep = {(student_id, seat_id) for student_id, seat_id, _ in rows
            if len(seats_of[student_id]) == 1 and len(students_of[seat_id]) == 1}
    clashing = [row for row in rows if row[:2] not in keep]
    # a student told about a seat keeps it, rather than one they never heard of
    emailed = _match([row[:2] for row in clashing if row[2]], set(), set())
    keep |= emailed
    keep |= _match([row[:2] for row in clashing if not row[2]],
                   {student_id for student_id, _ in emailed}, {seat_id for _, seat_id in emailed})
    deleted = [(student_id, seat_id) for student_id, seat_id, _ in rows if (student_id, seat_id) not in keep]
    for student_id, seat_id in deleted:
        bind.execute(table.delete().where(table.c.student_id == student_id, table.c.seat_id == seat_id))
    return len(deleted)


def _indexes():
    """seat_assignments' indexes by name, with whether each is unique."""
    inspector = sa.inspect(op.get_bind())
    return {index['name']: bool(index['unique']) for index in inspector.get_indexes('seat_assignments')}


def _set_unique(unique):
    if context.is_offline_mode():
        # `flask db upgrade --sql` has no database to look at: write the SQL for an up-to-date baseline
        existing = {f'ix_seat_assignments_{column}': not unique for column in COLUMNS}
    else:
        existing = _indexes()
    for column in COLUMNS:
        name = f'ix_seat_assignments_{column}'
        if existing.get(name) == unique:
            # e.g. a database that create_all built from the current models
            continue
        if name in existing:
            op.drop_index(name, table_name='seat_assignments')
        op.create_index(name, 'seat_assignments', [column], unique=unique)


def upgrade():
    _lock()
    if context.is_offline_mode():
        # which duplicates to delete depends on the rows, which a script written without the database
        # can't know: on a database with any, the script stops at the unique indexes, changing nothing
        logger.warning('Writing SQL without the database: delete any duplicate seat assignments before running it')
    else:
        deleted = _delete_duplicates()
        if deleted:
            logger.warning('Deleted %d seat assignments that gave a seat to a second student, or a student '
                           'a second seat: assign those students again', deleted)
    _set_unique(True)


def downgrade():
    _set_unique(False)
