import random
import unittest
from unittest.mock import MagicMock, patch, call

from server.services.core.assign import (
    Preference,
    is_seat_valid_for_preference,
    filter_seats_by_preference,
    get_preference_from_student,
    assign_students,
    assign_single_student
)

from server.typings.exception import NotEnoughSeatError, SeatOverrideError

# Mock Models
MockStudent = MagicMock
MockSeat = MagicMock
MockRoom = MagicMock
MockExam = MagicMock
# Mock the assignment to just return a tuple of its inputs for easy testing
MockSeatAssignment = MagicMock(side_effect=lambda student, seat: (student, seat))


class TestPreferenceClass(unittest.TestCase):
    """Tests the Preference data class."""

    def test_equality(self):
        p1 = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        p2 = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        self.assertEqual(p1, p2)

    def test_inequality(self):
        p1 = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        p3 = Preference(wants={'c'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        self.assertNotEqual(p1, p3)

    def test_hashability(self):
        p1 = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        p2 = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        p3 = Preference(wants={'c'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})

        pref_set = {p1, p2, p3}
        # p1 and p2 are duplicates, so the set should only have 2 unique items
        self.assertEqual(len(pref_set), 2)
        self.assertIn(p1, pref_set)
        self.assertIn(p3, pref_set)


class TestSeatPreferenceLogic(unittest.TestCase):
    """Tests the core validation and filtering functions."""

    def setUp(self):
        """Set up common mock rooms and seats for testing."""
        self.room1 = MockRoom(id=1)
        self.room2 = MockRoom(id=2)

        self.seat_a_window = MockSeat(attributes={'A', 'Window'}, room=self.room1)
        self.seat_b_aisle = MockSeat(attributes={'B', 'Aisle'}, room=self.room1)
        self.seat_c_window = MockSeat(attributes={'C', 'Window'}, room=self.room2)

    def test_is_seat_valid_all_pass(self):
        # Pref: wants 'window' (lowercase), avoids 'aisle', wants room 1
        pref = Preference(wants={'window'}, avoids={'aisle'}, room_wants={'1'}, room_avoids={'2'})
        # Seat: has 'Window' (uppercase), in room 1
        is_valid = is_seat_valid_for_preference(self.seat_a_window, pref)
        self.assertTrue(is_valid)

    def test_is_seat_valid_wants_fail(self):
        # Pref: wants 'D'
        pref = Preference(wants={'D'}, avoids=set(), room_wants=set(), room_avoids=set())
        is_valid = is_seat_valid_for_preference(self.seat_a_window, pref)
        self.assertFalse(is_valid)

    def test_is_seat_valid_avoids_fail(self):
        # Pref: avoids 'aisle' (lowercase)
        pref = Preference(wants=set(), avoids={'aisle'}, room_wants=set(), room_avoids=set())
        # Seat: has 'Aisle' (uppercase)
        is_valid = is_seat_valid_for_preference(self.seat_b_aisle, pref)
        self.assertFalse(is_valid)

    def test_is_seat_valid_room_wants_fail(self):
        # Pref: wants room 1
        pref = Preference(wants=set(), avoids=set(), room_wants={'1'}, room_avoids=set())
        # Seat: in room 2
        is_valid = is_seat_valid_for_preference(self.seat_c_window, pref)
        self.assertFalse(is_valid)

    def test_is_seat_valid_room_avoids_fail(self):
        # Pref: avoids room 2
        pref = Preference(wants=set(), avoids=set(), room_wants=set(), room_avoids={'2'})
        # Seat: in room 2
        is_valid = is_seat_valid_for_preference(self.seat_c_window, pref)
        self.assertFalse(is_valid)

    def test_is_seat_valid_empty_pref(self):
        # An empty preference should be valid for any seat
        pref = Preference(wants=set(), avoids=set(), room_wants=set(), room_avoids=set())
        is_valid = is_seat_valid_for_preference(self.seat_a_window, pref)
        self.assertTrue(is_valid)

    def test_filter_seats_by_preference(self):
        seats = [self.seat_a_window, self.seat_b_aisle, self.seat_c_window]
        # Pref: wants 'window'
        pref = Preference(wants={'window'}, avoids=set(), room_wants=set(), room_avoids=set())

        filtered = filter_seats_by_preference(seats, pref)

        self.assertEqual(len(filtered), 2)
        self.assertIn(self.seat_a_window, filtered)
        self.assertIn(self.seat_c_window, filtered)
        self.assertNotIn(self.seat_b_aisle, filtered)

    def test_get_preference_from_student(self):
        student = MockStudent(
            wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'}
        )
        pref = get_preference_from_student(student)

        expected_pref = Preference(wants={'a'}, avoids={'b'}, room_wants={'1'}, room_avoids={'2'})
        self.assertEqual(pref, expected_pref)


def _student(name, wants=(), avoids=(), room_wants=(), room_avoids=()):
    student = MockStudent(name=name, wants=set(wants), avoids=set(avoids),
                          room_wants=set(room_wants), room_avoids=set(room_avoids))
    student.__repr__ = lambda s: f"<MockStudent name={s.name}>"
    return student


def _seat(name, attributes, room):
    seat = MockSeat(name=name, attributes=set(attributes), room=room)
    seat.__repr__ = lambda s: f"<MockSeat name={s.name}>"
    return seat


def _exam(students, seats):
    exam = MockExam()
    exam.__repr__ = lambda s: "<MockExam>"
    exam.unassigned_students = list(students)
    exam.unassigned_seats = list(seats)
    return exam


def _check_valid(test, exam, assignments):
    """Every student seated once, in a distinct seat that meets their preference."""
    test.assertCountEqual([student for student, _ in assignments], exam.unassigned_students)
    seats = [seat for _, seat in assignments]
    test.assertEqual(len(set(map(id, seats))), len(seats))
    for student, seat in assignments:
        test.assertIn(seat, exam.unassigned_seats)
        test.assertTrue(is_seat_valid_for_preference(seat, get_preference_from_student(student)))


def _seating_exists(students, seats):
    """Brute force: can every student get a distinct seat that fits them?"""
    fits = [[i for i, seat in enumerate(seats) if is_seat_valid_for_preference(seat, get_preference_from_student(s))]
            for s in students]

    def place(k, taken):
        return k == len(students) or any(place(k + 1, taken | {i}) for i in fits[k] if i not in taken)
    return place(0, frozenset())


@patch('server.services.core.assign.SeatAssignment', MockSeatAssignment)
class TestAssignStudents(unittest.TestCase):
    """Tests the main 'assign_students' function."""

    def setUp(self):
        self.room1 = MockRoom(id=1, name='R1')
        self.room2 = MockRoom(id=2, name='R2')

    def test_assign_no_students(self):
        exam = _exam([], [_seat('seat_a1', {'A'}, self.room1)])
        self.assertEqual(assign_students(exam), [])

    def test_assign_simple_one_to_one(self):
        student = _student('s_a1', wants={'A'})
        seat = _seat('seat_a1', {'A'}, self.room1)
        self.assertEqual(assign_students(_exam([student], [seat])), [(student, seat)])

    def test_most_restricted_student_gets_the_only_seat_that_fits(self):
        s_a1 = _student('s_a1', wants={'A'})
        s_b1 = _student('s_b1', wants={'B'})
        seat_a1 = _seat('seat_a1', {'A'}, self.room1)
        seat_ab = _seat('seat_ab', {'A', 'B'}, self.room2)
        for _ in range(20):
            assignments = assign_students(_exam([s_a1, s_b1], [seat_a1, seat_ab]))
            self.assertCountEqual(assignments, [(s_b1, seat_ab), (s_a1, seat_a1)])

    def test_assign_not_enough_seats_error(self):
        s_b1, s_b2 = _student('s_b1', wants={'B'}), _student('s_b2', wants={'B'})
        exam = _exam([s_b1, s_b2], [_seat('seat_b1', {'B'}, self.room1), _seat('seat_a1', {'A'}, self.room1)])

        with self.assertRaises(NotEnoughSeatError) as cm:
            assign_students(exam)

        self.assertEqual(cm.exception.preference, Preference({'B'}, set(), set(), set()))
        self.assertCountEqual(cm.exception.students, [s_b1, s_b2])

    def test_overlapping_preferences_that_trip_up_greedy(self):
        """
        One student wants an aisle seat (x or y); three want the left-handed seats (x, z, w). The aisle
        student has fewer seats that fit, so goes first, and half the time takes x, which a left-handed
        student needs. Every run must still find the one seating that works.
        """
        x = _seat('x', {'aisle', 'left'}, self.room1)
        y = _seat('y', {'aisle'}, self.room1)
        z = _seat('z', {'left'}, self.room1)
        w = _seat('w', {'left'}, self.room2)
        aisle = _student('aisle', wants={'aisle'})
        lefties = [_student(f'left{i}', wants={'left'}) for i in range(3)]
        exam = _exam([aisle, *lefties], [x, y, z, w])
        for _ in range(50):
            assignments = assign_students(exam)
            _check_valid(self, exam, assignments)
            self.assertIn((aisle, y), assignments)

    def test_finds_a_seating_whenever_one_exists(self):
        """Random small exams with overlapping preferences, checked against brute force."""
        rng = random.Random(1234)
        attrs = ['a', 'b', 'c']
        rooms = [self.room1, self.room2]
        for trial in range(400):
            seats = [_seat(f'seat{i}', {x for x in attrs if rng.random() < 0.4}, rng.choice(rooms))
                     for i in range(rng.randint(1, 7))]
            students = []
            for i in range(rng.randint(1, len(seats))):
                kind = rng.random()
                students.append(_student(
                    f'student{i}',
                    wants={rng.choice(attrs)} if kind < 0.5 else set(),
                    avoids={rng.choice(attrs)} if 0.5 <= kind < 0.7 else set(),
                    room_wants={str(rng.choice(rooms).id)} if 0.7 <= kind < 0.85 else set(),
                    room_avoids={str(rng.choice(rooms).id)} if kind >= 0.85 else set()))
            exam = _exam(students, seats)
            with self.subTest(trial=trial):
                if _seating_exists(students, seats):
                    _check_valid(self, exam, assign_students(exam))
                else:
                    with self.assertRaises(NotEnoughSeatError):
                        assign_students(exam)

    def test_seats_are_drawn_at_random(self):
        """With spare seats, every seat that fits gets used some of the time, not just one class of them."""
        seats = [_seat(f'plain{i}', set(), self.room1) for i in range(3)] + \
            [_seat(f'left{i}', {'left'}, self.room2) for i in range(3)]
        students = [_student(f'student{i}') for i in range(2)] + [_student('lefty', wants={'left'})]
        exam = _exam(students, seats)
        used = set()
        for _ in range(200):
            assignments = assign_students(exam)
            _check_valid(self, exam, assignments)
            used |= {seat.name for _, seat in assignments}
        self.assertEqual(used, {seat.name for seat in seats})


@patch('server.services.core.assign.SeatAssignment', MockSeatAssignment)
@patch('server.services.core.assign.random.choice')
class TestAssignSingleStudent(unittest.TestCase):
    """Tests the 'assign_single_student' utility function."""

    def setUp(self):
        self.room1 = MockRoom(id=1, name='R1')
        self.room1.__repr__ = lambda s: f"<MockRoom id={s.id}>"
        self.room2 = MockRoom(id=2, name='R2')
        self.room2.__repr__ = lambda s: f"<MockRoom id={s.id}>"

        # Pref C: wants 'C', wants room 1
        self.pref_c_room1 = Preference(wants={'C'}, avoids=set(), room_wants={'1'}, room_avoids=set())
        self.student_c = MockStudent(
            name='s_c1', wants={'C'}, avoids=set(), room_wants={'1'}, room_avoids=set()
        )
        # make mock printable
        self.student_c.__repr__ = lambda s: f"<MockStudent name={s.name}>"

        # A valid seat for student_c
        self.seat_c1 = MockSeat(name='seat_c1', attributes={'C'}, room=self.room1)
        self.seat_c1.__repr__ = lambda s: f"<MockSeat name={s.name}>"
        # An invalid seat (wrong room)
        self.seat_c2_wrong_room = MockSeat(name='seat_c2', attributes={'C'}, room=self.room2)
        self.seat_c2_wrong_room.__repr__ = lambda s: f"<MockSeat name={s.name}>"
        # An invalid seat (wrong attr)
        self.seat_d1 = MockSeat(name='seat_d1', attributes={'D'}, room=self.room1)
        self.seat_d1.__repr__ = lambda s: f"<MockSeat name={s.name}>"

        self.exam = MockExam()
        self.exam.__repr__ = lambda s: "<MockExam>"
        # Note: exam.unassigned_seats is a list in this function's logic
        self.exam.unassigned_seats = [self.seat_c1, self.seat_c2_wrong_room, self.seat_d1]

    def test_assign_single_auto_success(self, mock_random_choice):
        # Auto-assign, no seat specified, respects restrictions

        # `filter_seats_by_preference` will return [self.seat_c1]
        # mock random.choice to pick it
        mock_random_choice.return_value = self.seat_c1

        assignment = assign_single_student(self.exam, self.student_c, ignore_restrictions=False)

        self.assertEqual(assignment, (self.student_c, self.seat_c1))
        mock_random_choice.assert_called_once_with([self.seat_c1])

    def test_assign_single_auto_no_valid_seats_error(self, mock_random_choice):
        # Auto-assign, but no seats meet preference
        self.exam.unassigned_seats = [self.seat_c2_wrong_room, self.seat_d1]

        with self.assertRaises(NotEnoughSeatError):
            assign_single_student(self.exam, self.student_c, ignore_restrictions=False)

        mock_random_choice.assert_not_called()

    def test_assign_single_auto_ignore_restrictions(self, mock_random_choice):
        # Auto-assign, ignoring restrictions. Should pick from *all* unassigned seats.
        self.exam.unassigned_seats = [self.seat_c1, self.seat_c2_wrong_room, self.seat_d1]
        mock_random_choice.return_value = self.seat_d1   # Pick an otherwise invalid seat

        assignment = assign_single_student(self.exam, self.student_c, ignore_restrictions=True)

        self.assertEqual(assignment, (self.student_c, self.seat_d1))
        # Verifies it's choosing from all 3 seats
        mock_random_choice.assert_called_once_with(
            [self.seat_c1, self.seat_c2_wrong_room, self.seat_d1]
        )

    def test_assign_single_specific_seat_success(self, mock_random_choice):
        # Assign to a specific, valid seat
        assignment = assign_single_student(
            self.exam, self.student_c, seat=self.seat_c1, ignore_restrictions=False
        )

        self.assertEqual(assignment, (self.student_c, self.seat_c1))
        mock_random_choice.assert_not_called()   # No random choice needed

    def test_assign_single_specific_seat_override_error(self, mock_random_choice):
        # Assign to a specific seat that is NOT valid (wrong room)
        with self.assertRaises(SeatOverrideError):
            assign_single_student(
                self.exam, self.student_c, seat=self.seat_c2_wrong_room, ignore_restrictions=False
            )

    def test_assign_single_specific_seat_not_in_exam_error(self, mock_random_choice):
        # Assign to a specific seat that is not in the unassigned list
        seat_taken = MockSeat(name='seat_taken', attributes={'C'}, room=self.room1)
        # Note: seat_taken is not in self.exam.unassigned_seats

        with self.assertRaises(SeatOverrideError):
            assign_single_student(
                self.exam, self.student_c, seat=seat_taken, ignore_restrictions=False
            )

    def test_assign_single_specific_seat_ignore_restrictions_success(self, mock_random_choice):
        # Assign to a specific, "invalid" seat, but ignoring restrictions
        assignment = assign_single_student(
            self.exam, self.student_c, seat=self.seat_d1, ignore_restrictions=True
        )

        self.assertEqual(assignment, (self.student_c, self.seat_d1))
        mock_random_choice.assert_not_called()


if __name__ == '__main__':
    unittest.main(argv=['first-arg-is-ignored'], exit=False)
