"""One assignment per seat and per student.

Revision ID: 0002_unique_seat_assignments
Revises: 0001_baseline
Create Date: 2026-12-10 12:00:00.000000

seat_assignments' primary key is (student_id, seat_id), which let two requests (a double-clicked
"Assign", or two staff at once) give one seat to two students, or one student two seats. Its
indexes on seat_id and student_id become unique.

A database may already hold such duplicates. The upgrade goes through the assignments, those students
were emailed about first, then by student id and seat id, keeping each one whose student and seat
aren't already kept; it deletes the rest and logs how many, so the students left without a seat can
be assigned again.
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


def _delete_duplicates():
    """Deletes assignments until each seat and each student has at most one, and returns how many."""
    bind = op.get_bind()
    table = sa.table('seat_assignments', sa.column('student_id'), sa.column('seat_id'), sa.column('emailed'))
    # emailed ones first: a student told about a seat keeps it, rather than one they never heard of
    rows = [(row.student_id, row.seat_id) for row in bind.execute(
        sa.select(table.c.student_id, table.c.seat_id)
        .order_by(table.c.emailed.desc(), table.c.student_id, table.c.seat_id))]
    # in one pass, so a row is only deleted for a row that is kept: two passes (one per seat, then
    # one per student) could drop a seat's only other student for a row the second pass then deletes
    keep, seats, students = set(), set(), set()
    for student_id, seat_id in rows:
        if student_id not in students and seat_id not in seats:
            keep.add((student_id, seat_id))
            students.add(student_id)
            seats.add(seat_id)
    deleted = [(student_id, seat_id) for student_id, seat_id in rows if (student_id, seat_id) not in keep]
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
