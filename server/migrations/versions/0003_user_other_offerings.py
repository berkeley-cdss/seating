"""Save the courses a user is in other than as staff or a student, for the offerings page.

Revision ID: 0003_user_other_offerings
Revises: 0002_unique_seat_assignments
Create Date: 2026-12-10 12:00:00.000000

Empty for users who signed in before this, until they sign in again or import courses. A database
made by `create_all` (see 0001_baseline) may have the column already, and is only stamped.
"""
from alembic import context, op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0003_user_other_offerings'
down_revision = '0002_unique_seat_assignments'
branch_labels = None
depends_on = None


def upgrade():
    if context.is_offline_mode():
        has_column = False
    else:
        has_column = 'other_offerings' in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('users')}
    if has_column:
        return
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('other_offerings', sa.Text(), server_default='', nullable=False))


def downgrade():
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('other_offerings')
