import random
from collections import defaultdict

from server.models import Seat, SeatAssignment, Student
from server.typings.exception import NotEnoughSeatError, SeatOverrideError
from server.utils.misc import arr_to_dict


class Preference:
    def __init__(self, wants: set[str], avoids: set[str], room_wants: set[str], room_avoids: set[str]):
        self.wants = wants
        self.avoids = avoids
        self.room_wants = room_wants
        self.room_avoids = room_avoids

    def __hash__(self):
        return hash((frozenset(self.wants), frozenset(self.avoids), frozenset(self.room_wants), frozenset(self.room_avoids)))

    def __eq__(self, other):
        return (self.wants, self.avoids, self.room_wants, self.room_avoids) == (other.wants, other.avoids, other.room_wants, other.room_avoids)  # noqa

    def __repr__(self):
        return f'Preference(wants={self.wants}, avoids={self.avoids}, room_wants={self.room_wants}, room_avoids={self.room_avoids})'  # noqa


def _seat_features(seat: Seat):
    """
    The two things a preference is matched against: the seat's lower-cased attributes and its room id.
    Computed once per seat, since assignment compares every seat against every distinct preference.
    """
    return {attr.lower() for attr in seat.attributes}, seat.room.id


def _features_match_preference(attrs: set[str], room_id, preference: Preference):
    if not all(want.lower() in attrs for want in preference.wants):
        return False
    if any(avoid.lower() in attrs for avoid in preference.avoids):
        return False
    if preference.room_wants and not any(int(a) == room_id for a in preference.room_wants):
        return False
    return all(int(a) != room_id for a in preference.room_avoids)


def is_seat_valid_for_preference(seat: Seat, preference: Preference):
    """
    Check if a seat is valid for a given preference.
    Comparison of attributes is case-insensitive.
    """
    attrs, room_id = _seat_features(seat)
    return _features_match_preference(attrs, room_id, preference)


def filter_seats_by_preference(seats, preference: Preference):
    """
    Return seats available for a given preference.
    Comparison of attributes is case-insensitive.
    """
    return [seat for seat in seats if is_seat_valid_for_preference(seat, preference)]


def get_preference_from_student(student):
    return Preference(student.wants, student.avoids, student.room_wants, student.room_avoids)


def assign_students(exam):
    """
    Seat every unassigned student in a free seat that meets their preference, or raise
    NotEnoughSeatError if no such seating exists. Assignment is random, like drawing, for each
    student in turn, a free seat at random from the seats that fit them.

    Seats that fit exactly the same preferences are interchangeable, as are students with the same
    preference, so the work is done on counts of (preference, seat class) pairs rather than on
    individual students and seats, then turned into assignments at the end:
    1. Group students by preference, and seats into classes by the set of preferences they fit.
    2. Greedily seat the most restricted preference first, in a class drawn in proportion to its free
       seats: the same choices as drawing a random free seat that fits.
    3. Greedy can paint itself into a corner when preferences overlap. Each student it could not
       seat is seated by moving others along an augmenting path (bipartite matching), which always
       finds room if any valid seating of everyone exists.
    4. Hand out shuffled seats of each class to shuffled students of each preference.
    """
    # These two properties each run a single query that also loads the assignment
    # (or lack of one) for every row. Do not iterate `exam.students` / `exam.seats`
    # and check `.assignment` here: that is one query per student and per seat.
    students = exam.unassigned_students
    if not students:
        return []

    students_by_pref: dict[Preference, list[Student]] = \
        arr_to_dict(students, key_getter=get_preference_from_student)
    prefs = list(students_by_pref)
    seating = _Seating(prefs, exam.unassigned_seats)

    unseated = seating.seat_greedily([len(students_by_pref[pref]) for pref in prefs])
    for p, missing in enumerate(unseated):
        for _ in range(missing):
            if not seating.augment(p):
                raise NotEnoughSeatError(exam, students_by_pref[prefs[p]], prefs[p])

    return seating.assignments(students_by_pref)


class _Seating:
    """
    Which preferences' students sit in which seat classes, as counts. Preferences and classes are
    referred to by their index in `prefs` and `classes`.
    """

    def __init__(self, prefs: list[Preference], seats):
        self.prefs = prefs
        # seat class: the set of preferences a seat fits
        self.seats_by_class: dict[frozenset[int], list[Seat]] = defaultdict(list)
        for seat in seats:
            attrs, room_id = _seat_features(seat)
            fits = frozenset(p for p, pref in enumerate(prefs) if _features_match_preference(attrs, room_id, pref))
            if fits:
                self.seats_by_class[fits].append(seat)
        self.classes = list(self.seats_by_class)
        self.classes_of_pref = [[c for c, fits in enumerate(self.classes) if p in fits] for p in range(len(prefs))]
        self.prefs_of_class = [sorted(fits) for fits in self.classes]
        # free seats in each class
        self.free = [len(self.seats_by_class[fits]) for fits in self.classes]
        # placed[p][c]: how many students of preference p sit in class c
        self.placed = [defaultdict(int) for _ in prefs]

    def seat_greedily(self, counts):
        """
        Seat counts[p] students of each preference p, most restricted preference first, each in a
        class drawn in proportion to its free seats. Returns how many of each it could not seat.
        """
        free_for_pref = [sum(self.free[c] for c in cs) for cs in self.classes_of_pref]
        waiting = list(counts)
        unseated = [0] * len(counts)
        active = {p for p, n in enumerate(waiting) if n}
        while active:
            p = min(active, key=lambda q: free_for_pref[q])
            waiting[p] -= 1
            if not waiting[p]:
                active.discard(p)
            if not free_for_pref[p]:
                unseated[p] += 1
                continue
            c = random.choices(self.classes_of_pref[p], [self.free[c] for c in self.classes_of_pref[p]])[0]
            self.placed[p][c] += 1
            self.free[c] -= 1
            for q in self.prefs_of_class[c]:
                free_for_pref[q] -= 1
        return unseated

    def augment(self, start):
        """
        Seat one more student of preference `start`: find a path start -> class c1 -> preference q1 ->
        class c2 -> ... -> class ck with a free seat, where each q_i has a student in c_i who also fits
        c_(i+1), then move each of those students one class along. Breadth-first, so paths are short and
        as few students as possible move. Returns False if there is no such path, which means no seating
        of everyone exists (Berge's theorem).
        """
        came_from = {}  # class -> (preference that reached it, class that preference was reached from)
        frontier = [(start, None)]
        seen_prefs = {start}
        while frontier:
            next_frontier = []
            for p, via in frontier:
                for c in self.classes_of_pref[p]:
                    if c in came_from:
                        continue
                    came_from[c] = (p, via)
                    if self.free[c]:
                        self._shift_along(came_from, c)
                        return True
                    for q in self.prefs_of_class[c]:
                        if q not in seen_prefs and self.placed[q].get(c):
                            seen_prefs.add(q)
                            next_frontier.append((q, c))
            frontier = next_frontier
        return False

    def _shift_along(self, came_from, c):
        """Take a free seat in class c, then walk the path back, moving a student of each preference on it one class along."""
        self.free[c] -= 1
        while c is not None:
            p, via = came_from[c]
            self.placed[p][c] += 1
            if via is not None:
                self.placed[p][via] -= 1
            c = via

    def assignments(self, students_by_pref):
        """Hand out the shuffled seats of each class to the shuffled students of each preference."""
        for class_seats in self.seats_by_class.values():
            random.shuffle(class_seats)
        assignments = []
        for p, pref in enumerate(self.prefs):
            pref_students = list(students_by_pref[pref])
            random.shuffle(pref_students)
            for c, n in self.placed[p].items():
                class_seats = self.seats_by_class[self.classes[c]]
                assignments.extend(SeatAssignment(student=pref_students.pop(), seat=class_seats.pop())
                                   for _ in range(n))
        return assignments


def assign_single_student(exam, student, seat=None, ignore_restrictions=False, other_than=None):
    """
    Assign a single student to a seat.
    If a seat is not provided, try to find a seat that meets the student's requirements (if ignore_restrictions is False),
    or just any seat that is available (if ignore_restrictions is True).
    If a seat is provided, check if the seat is available and meets the student's requirements
    (if ignore_restrictions is False), or only check if the seat is available (if ignore_restrictions is True).
    Then, the chosen seat is assigned to the student.

    The original assignment will NOT be removed! It is the caller's responsibility to remove the original assignment if needed.
    A seat picked for the student is never the seat with id `other_than`: the seat a caller that has removed
    the original assignment is moving the student out of.
    """
    preference: Preference = get_preference_from_student(student)
    seats: list[Seat] = filter_seats_by_preference(exam.unassigned_seats, preference) \
        if not ignore_restrictions else exam.unassigned_seats

    # if a seat is provided, check it
    if seat and seat not in seats:
        raise SeatOverrideError(
            student, seat,
            "Seat is already taken or does not exist in the exam, or does not meet the student's requirements.")

    # if seat is not provided, try getting a seat that meets the student's requirements
    if not seat:
        seats = [candidate for candidate in seats if candidate.id != other_than]
        if not seats:
            raise NotEnoughSeatError(exam, [student], preference)
        seat = random.choice(seats)

    # create and return a new assignment
    return SeatAssignment(student=student, seat=seat)
