"""
The migrations build the schema the models describe, both on a new database and on one made
by `create_all` before migrations existed.
"""
import argparse
import os

import alembic.command
import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade

import config
from server.application import MIGRATIONS_DIR, create_app
from server.models import db


@pytest.fixture()
def migrations_app(tmp_path):
    """An app on its own empty SQLite database, so the tests can run the migrations on it."""
    class Config(config.DevelopmentConfig):
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{tmp_path / "migrations.db"}'

    app = create_app(Config)
    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


def sql(statement, **params):
    with db.engine.begin() as connection:
        result = connection.execute(sa.text(statement), params)
        return result.all() if result.returns_rows else None


def schema_differences():
    with db.engine.connect() as connection:
        return compare_metadata(MigrationContext.configure(connection), db.metadata)


def tables():
    return set(sa.inspect(db.engine).get_table_names())


def test_new_database_matches_the_models(migrations_app):
    """A database built by the migrations is exactly what the models describe, so a model
    change needs a migration."""
    upgrade()
    assert schema_differences() == []


def test_database_from_before_migrations_keeps_its_data(migrations_app):
    """An older database built with create_all, without the newer table and columns, gets
    them, and keeps its rows."""
    db.create_all()
    sql('DROP TABLE canvas_tokens')
    sql('ALTER TABLE offerings DROP COLUMN is_hidden')
    sql('ALTER TABLE students DROP COLUMN canvas_sid')
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at) VALUES (1, '101', 'CS 1', 'CS1', '2026')")

    upgrade()

    assert schema_differences() == []
    assert sql('SELECT canvas_id, is_hidden FROM offerings') == [('101', False)]
    assert sql('SELECT version_num FROM alembic_version') == [('0002_unique_seat_assignments',)]


def test_missing_required_column_is_refused(migrations_app):
    """A column that can't be added without a value stops the upgrade, rather than being left
    out or filled in with a guess. (`flask db upgrade` then exits with 1, so a deploy doesn't
    start.)"""
    db.create_all()
    sql('ALTER TABLE offerings DROP COLUMN code')

    # alembic itself, so the error isn't turned into an exit by Flask-Migrate
    alembic_config = migrations_app.extensions['migrate'].migrate.get_config()
    with pytest.raises(RuntimeError, match='offerings.code is missing'):
        alembic.command.upgrade(alembic_config, 'head')
    # not recorded as done, so the next upgrade tries again
    assert sql('SELECT version_num FROM alembic_version') == []


def test_database_already_up_to_date_is_only_stamped(migrations_app):
    db.create_all()
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at, is_hidden) "
        "VALUES (1, '101', 'CS 1', 'CS1', '2026', 1)")

    upgrade()

    assert schema_differences() == []
    assert sql('SELECT is_hidden FROM offerings') == [(True,)]


def test_downgrade_removes_every_table(migrations_app):
    upgrade()
    downgrade(revision='base')
    assert tables() == {'alembic_version'}


def test_resetdb_builds_the_database_again(migrations_app):
    upgrade()
    runner = migrations_app.test_cli_runner()

    result = runner.invoke(args=['dropdb'], input='y\n')
    assert result.exit_code == 0, result.output
    assert tables() == set()

    result = runner.invoke(args=['initdb'])
    assert result.exit_code == 0, result.output
    assert schema_differences() == []
    assert sql('SELECT version_num FROM alembic_version') == [('0002_unique_seat_assignments',)]


def autogenerate(app, version_path):
    """What `flask db migrate` writes, into version_path rather than the repository."""
    alembic_config = app.extensions['migrate'].migrate.get_config()
    alembic_config.set_main_option('path_separator', 'os')
    alembic_config.set_main_option(
        'version_locations', os.pathsep.join([os.path.join(MIGRATIONS_DIR, 'versions'), str(version_path)]))
    # as `flask db migrate` sets them, which env.py reads
    alembic_config.cmd_opts = argparse.Namespace(autogenerate=True)
    alembic.command.revision(alembic_config, message='change', autogenerate=True, version_path=str(version_path))
    return [path.read_text() for path in version_path.glob('*.py')]


def test_autogenerate_writes_nothing_without_a_change(migrations_app, tmp_path):
    upgrade()
    assert autogenerate(migrations_app, tmp_path) == []


def test_autogenerate_writes_string_sets_as_text(migrations_app, tmp_path):
    """So a generated migration doesn't import server.models."""
    upgrade()
    sql('ALTER TABLE students DROP COLUMN wants')
    sql('ALTER TABLE students DROP COLUMN sid')

    [migration] = autogenerate(migrations_app, tmp_path)

    assert "sa.Column('wants', sa.Text(), nullable=False)" in migration
    assert "sa.Column('sid', sa.String(length=255), nullable=True)" in migration
    assert 'server.models' not in migration


def test_offline_upgrade_writes_the_sql_for_every_table(migrations_app, capsys):
    """`flask db upgrade --sql` prints the SQL without touching the database."""
    upgrade(sql=True)
    printed = capsys.readouterr().out
    for table in ('offerings', 'users', 'canvas_tokens', 'exams', 'rooms', 'students', 'seats', 'seat_assignments'):
        assert f'CREATE TABLE {table} ' in printed
    assert tables() == set()


def seat_assignment_indexes():
    return {index['name']: bool(index['unique']) for index in sa.inspect(db.engine).get_indexes('seat_assignments')
            if index['column_names'] != ['emailed']}


def test_unique_seat_assignments_drops_duplicates_and_refuses_new_ones(migrations_app):
    """Two students in one seat, or one student in two seats, were possible before 0002: the upgrade
    keeps one of each, and the database refuses them from then on."""
    upgrade(revision='0001_baseline')
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at) VALUES (1, '101', 'CS 1', 'CS1', '2026')")
    sql("INSERT INTO exams (id, offering_canvas_id, name, display_name, is_active) VALUES (1, '101', 'mt', 'MT', 1)")
    sql("INSERT INTO rooms (id, exam_id, name, display_name) VALUES (1, 1, 'r', 'R')")
    for seat in (1, 2, 3, 4):
        sql("INSERT INTO seats (id, room_id, fixed, name, attributes) VALUES (:id, 1, 1, :name, '')",
            id=seat, name=f'A{seat}')
    for student in (1, 2, 3, 4):
        sql("INSERT INTO students (id, exam_id, canvas_id, email, name, wants, avoids, room_wants, room_avoids) "
            "VALUES (:id, 1, :id, 'x@y.edu', 'X', '', '', '', '')", id=student)
    # seat 1 has students 1 and 2; student 3 has seats 2 and 3; student 4 has seat 4 alone
    for student, seat in [(1, 1), (2, 1), (3, 2), (3, 3), (4, 4)]:
        sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (:student, :seat, 0)',
            student=student, seat=seat)

    upgrade()

    assert sql('SELECT student_id, seat_id FROM seat_assignments ORDER BY student_id') == [(1, 1), (3, 2), (4, 4)]
    assert schema_differences() == []
    with pytest.raises(sa.exc.IntegrityError):
        sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (2, 1, 0)')
    with pytest.raises(sa.exc.IntegrityError):
        sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (1, 3, 0)')


def test_unique_seat_assignments_keeps_a_seat_whose_other_student_moves_on(migrations_app):
    """Student 1 has seats 1 and 2, and student 2 seat 2: keeping student 1 in seat 1 frees seat 2,
    so student 2 keeps it, rather than being dropped for the row of student 1 that goes too."""
    upgrade(revision='0001_baseline')
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at) VALUES (1, '101', 'CS 1', 'CS1', '2026')")
    sql("INSERT INTO exams (id, offering_canvas_id, name, display_name, is_active) VALUES (1, '101', 'mt', 'MT', 1)")
    sql("INSERT INTO rooms (id, exam_id, name, display_name) VALUES (1, 1, 'r', 'R')")
    for n in (1, 2):
        sql("INSERT INTO seats (id, room_id, fixed, name, attributes) VALUES (:n, 1, 1, :name, '')", n=n, name=f'A{n}')
        sql("INSERT INTO students (id, exam_id, canvas_id, email, name, wants, avoids, room_wants, room_avoids) "
            "VALUES (:n, 1, :n, 'x@y.edu', 'X', '', '', '', '')", n=n)
    for student, seat in [(1, 1), (1, 2), (2, 2)]:
        sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (:student, :seat, 0)',
            student=student, seat=seat)

    upgrade()

    assert sql('SELECT student_id, seat_id FROM seat_assignments ORDER BY student_id') == [(1, 1), (2, 2)]


@pytest.mark.parametrize('rows, kept', [
    # keeping the first row, (1, 1), would leave student 2 without a seat
    ([(1, 1), (1, 2), (2, 1)], [(1, 2), (2, 1)]),
    # a chain, where only moving every student off their lowest seat seats them all
    ([(1, 1), (1, 2), (2, 2), (2, 3), (3, 1)], [(1, 2), (2, 3), (3, 1)]),
])
def test_unique_seat_assignments_seats_as_many_students_as_it_can(migrations_app, rows, kept):
    upgrade(revision='0001_baseline')
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at) VALUES (1, '101', 'CS 1', 'CS1', '2026')")
    sql("INSERT INTO exams (id, offering_canvas_id, name, display_name, is_active) VALUES (1, '101', 'mt', 'MT', 1)")
    sql("INSERT INTO rooms (id, exam_id, name, display_name) VALUES (1, 1, 'r', 'R')")
    for n in (1, 2, 3):
        sql("INSERT INTO seats (id, room_id, fixed, name, attributes) VALUES (:n, 1, 1, :name, '')", n=n, name=f'A{n}')
        sql("INSERT INTO students (id, exam_id, canvas_id, email, name, wants, avoids, room_wants, room_avoids) "
            "VALUES (:n, 1, :n, 'x@y.edu', 'X', '', '', '', '')", n=n)
    for student, seat in rows:
        sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (:student, :seat, 0)',
            student=student, seat=seat)

    upgrade()

    assert sql('SELECT student_id, seat_id FROM seat_assignments ORDER BY student_id') == kept


def test_unique_seat_assignments_keeps_the_seat_a_student_was_emailed_about(migrations_app):
    upgrade(revision='0001_baseline')
    sql("INSERT INTO offerings (id, canvas_id, name, code, start_at) VALUES (1, '101', 'CS 1', 'CS1', '2026')")
    sql("INSERT INTO exams (id, offering_canvas_id, name, display_name, is_active) VALUES (1, '101', 'mt', 'MT', 1)")
    sql("INSERT INTO rooms (id, exam_id, name, display_name) VALUES (1, 1, 'r', 'R')")
    for n in (1, 2):
        sql("INSERT INTO seats (id, room_id, fixed, name, attributes) VALUES (:n, 1, 1, :name, '')", n=n, name=f'A{n}')
    sql("INSERT INTO students (id, exam_id, canvas_id, email, name, wants, avoids, room_wants, room_avoids) "
        "VALUES (1, 1, '1', 'x@y.edu', 'X', '', '', '', '')")
    # seat 2 is the one in their email, though seat 1 has the lower id
    sql('INSERT INTO seat_assignments (student_id, seat_id, emailed) VALUES (1, 1, 0), (1, 2, 1)')

    upgrade()

    assert sql('SELECT student_id, seat_id, emailed FROM seat_assignments') == [(1, 2, True)]


def test_unique_seat_assignments_downgrades_to_plain_indexes(migrations_app):
    upgrade()
    assert seat_assignment_indexes() == {'ix_seat_assignments_seat_id': True, 'ix_seat_assignments_student_id': True}

    downgrade(revision='0001_baseline')

    assert seat_assignment_indexes() == {'ix_seat_assignments_seat_id': False, 'ix_seat_assignments_student_id': False}


def test_offline_upgrade_writes_the_unique_seat_assignment_indexes(migrations_app, capsys):
    upgrade(sql=True)
    printed = capsys.readouterr().out
    assert 'CREATE UNIQUE INDEX ix_seat_assignments_seat_id' in printed
    assert 'CREATE UNIQUE INDEX ix_seat_assignments_student_id' in printed


def test_unique_seat_assignments_matches_along_paths_deeper_than_pythons_recursion_limit():
    """Each student holds their own seat and could take the next; the last one wants only seat 0, so
    seating them moves all 5000 along by one."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).parents[2] / 'server/migrations/versions/0002_unique_seat_assignments.py'
    spec = importlib.util.spec_from_file_location('unique_seat_assignments', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    n = 5000
    rows = [(i, i) for i in range(n)] + [(i, i + 1) for i in range(n)] + [(n, 0)]

    kept = migration._match(rows, set(), set())

    assert kept == {(i, i + 1) for i in range(n)} | {(n, 0)}
