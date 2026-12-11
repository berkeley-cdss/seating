"""One assignment per seat and per student.

Revision ID: 0002_unique_seat_assignments
Revises: 0001_baseline
Create Date: 2026-12-10 12:00:00.000000

seat_assignments' primary key is (student_id, seat_id), which let two requests (a double-clicked
"Assign", or two staff at once) give one seat to two students, or one student two seats. Its
indexes on seat_id and student_id become unique.

A database may already hold such duplicates. The upgrade keeps one assignment of each seat (that of
the student with the lowest id), then one of each student (the lowest seat id), deletes the rest and
logs how many, so the students left without a seat can be assigned again.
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


def _delete_duplicates():
    """Deletes all but one assignment of each seat, then of each student, and returns how many."""
    bind = op.get_bind()
    table = sa.table('seat_assignments', sa.column('student_id'), sa.column('seat_id'))
    rows = bind.execute(sa.select(table.c.student_id, table.c.seat_id)
                        .order_by(table.c.student_id, table.c.seat_id)).all()
    # done in Python, not in one DELETE with a subquery on the same table, which MySQL refuses
    one_per_seat = {}
    for student_id, seat_id in sorted(rows, key=lambda row: (row.seat_id, row.student_id)):
        one_per_seat.setdefault(seat_id, student_id)
    one_per_student = {}
    for seat_id, student_id in sorted(one_per_seat.items(), key=lambda item: (item[1], item[0])):
        one_per_student.setdefault(student_id, seat_id)
    keep = set(one_per_student.items())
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
        if name not in existing:
            op.create_index(name, 'seat_assignments', [column], unique=unique)
            continue
        # MySQL won't drop the only index on a foreign key's column, so a stand-in covers it while
        # the index is made again
        stand_in = f'{name}_tmp'
        op.create_index(stand_in, 'seat_assignments', [column], unique=unique)
        op.drop_index(name, table_name='seat_assignments')
        op.create_index(name, 'seat_assignments', [column], unique=unique)
        op.drop_index(stand_in, table_name='seat_assignments')


def upgrade():
    if not context.is_offline_mode():
        deleted = _delete_duplicates()
        if deleted:
            logger.warning('Deleted %d seat assignments that gave a seat to a second student, or a student '
                           'a second seat: assign those students again', deleted)
    _set_unique(True)


def downgrade():
    _set_unique(False)
