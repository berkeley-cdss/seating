# For Course Staff

This guide is for instructors and course staff who use the seating tool to run exams. It walks through
setting up one exam from start to finish, then covers importing, exporting and room preferences in more
detail.

The rooms the app knows about are kept in the [standard room sheet](https://docs.google.com/spreadsheets/d/16a1uZJl54A5_J2XpyzIBblH7LPlFCKc5Cx86CFTbZTA/edit?usp=sharing)
(Berkeley sign-in required). To see a room's seat map, or to build a new layout from one, use the
[Room Preview](layout-preview.md).

## Contents

- [Step 1: Sign in](#step-1-sign-in)
- [Step 2: Set up your course](#step-2-set-up-your-course)
- [Step 3: Create an exam](#step-3-create-an-exam)
- [Step 4: Add rooms](#step-4-add-rooms)
- [Step 5: Import students](#step-5-import-students)
- [Step 6: Set student preferences](#step-6-set-student-preferences)
- [Step 7: Assign seats](#step-7-assign-seats)
- [Step 8: Email students](#step-8-email-students)
- [Step 9: Show the seat map](#step-9-show-the-seat-map)
- [Importing students from a file or sheet](#importing-students-from-a-file-or-sheet)
- [Import options](#import-options)
- [Room sheet format](#room-sheet-format)
- [Exporting students](#exporting-students)
- [Room preferences](#room-preferences)

## Step 1: Sign in

Click **Log in** and sign in with bCourses, which uses your CalNet ID. Your bCourses enrollments
decide which courses you can manage: you are staff in the app for any course where you are a teacher or
TA in bCourses.

![Seating tool welcome page](https://github.com/berkeley-cdss/seating/assets/82516689/e69f1a4b-7906-48de-99f1-bbce47346277)

The app reads your courses when you sign in. If you were just added to a course in bCourses, log out
and sign in again to see it.

## Step 2: Set up your course

**Offerings** lists your courses (the app calls them "course offerings") in three groups: courses you
are staff in, courses you are a student in, and other courses that use the app. Each row shows the
course's start month and its name.

![Offerings page showing "Staff Course Offerings", "Student Course Offerings" and "Other Course Offerings"](https://github.com/berkeley-cdss/seating/assets/82516689/3175adeb-4ca2-4921-8319-fd04617013f5)

If your course isn't under **Staff Course Offerings**, it hasn't been set up in the app yet. Click
**Import courses from bCourses**, check the course, and click **Import**. Only courses where you are staff
in bCourses are listed. If one is missing, make sure its bCourses site exists and is active.

!["Add New Course Offerings" page](https://github.com/berkeley-cdss/seating/assets/82516689/72bb4c7f-21d6-49a0-a04d-9dd5d5affe53)

To remove an old course from the list, click its hide icon (the crossed-out eye). Its exams are kept,
and importing it again from bCourses brings it back.

Click a course under **Staff Course Offerings** to manage its exams.

## Step 3: Create an exam

The course's page lists its exams. If other staff have already created some, click one to work on it.

![Exams page with two exams](https://github.com/berkeley-cdss/seating/assets/82516689/6f4681ed-d064-4ff5-a4bf-722bce5f7b73)

To create one, click **Add exam**, type the name students will see (such as "Midterm 1") in
**Exam Display Name**, and click **Create**. The app makes the exam's address from that name
(`midterm_1`), so a name needs at least one letter or number.

**Set Active?** marks the exam as the course's current one. The active exam is highlighted and listed
first, and students see the same list. Click an exam's star to make it active or not. The pencil
renames an exam, and the **×** deletes it along with its rooms, students and seats.

## Step 4: Add rooms

Click an exam to see its rooms: the actual rooms students sit in for it.

![Rooms page with "No room set up yet."](https://github.com/berkeley-cdss/seating/assets/82516689/b87c493e-b9df-4be2-8135-5836b1a08d89)

Click **Add rooms**. There are four ways to add one:

- **Import from the standard room sheet**: pick from the rooms staff have mapped over the years. This is the usual
  way.
- **Import from a custom sheet**: a tab of your own Google Sheet, in the [room sheet format](#room-sheet-format).
  **Preview** shows the room before you create it. Share the sheet with the address shown on the import
  page, as a Viewer: the sheet can stay private.
- **Import from CSV upload**: the same format, as a file. To check a file first, open it in the
  [Room Preview](layout-preview.md).
- **Manual entry**: a room of movable seats only (desks or chairs with no fixed position), described by
  how many seats of each kind it has.

To import from the standard room sheet, open **Import from the standard room sheet**, check each room you want, and
optionally enter the start time and length of the exam in those rooms. Then click **Import**.

![Import from the standard room sheet with 2060 VLSB checked and a start time and duration entered](https://github.com/berkeley-cdss/seating/assets/82516689/59becba7-eacf-4310-8cd7-3ef5b71fb6dd)

The room is now listed for the exam.

![Rooms page listing 2060 VLSB](https://github.com/berkeley-cdss/seating/assets/82516689/941240ad-70b3-473c-9027-212db021633a)

Use the pencil to change a room's name, time or movable seats, and the **×** to delete it. To use the
same room for more than one session, add it again with a different start time. The **Rooms** menu at
the top of the page links to each room's seat map.

## Step 5: Import students

Click **Students** at the top of the page. A new exam has none yet.

![Students page with no students](https://github.com/berkeley-cdss/seating/assets/82516689/a394e18f-8b0f-4299-90d4-3e947d0621c0)

Each exam has its own rooms and students, even within one course. Not every student takes every exam
(after late drops, for example), and different exams usually use different rooms.

Click the **Add/Update Students** icon (the person with a plus). The simplest way to start is
**Import bCourses roster**, at the top of the page, which takes the course's students from bCourses: their names, emails and IDs.
Leave the options as they are for a first import; they matter when you import again and the new data
differs from what the app has (see [Import options](#import-options)).

A large class can take 10 to 20 seconds. Keep the page open until it returns you to the students list.

![Students page listing the imported students](https://github.com/berkeley-cdss/seating/assets/82516689/c5ed457a-2e7c-4ddf-a515-8372647788a0)

If some students can't be imported, for example because bCourses has no email for them, the app lists
them. Check that list, and add anyone who still needs to take the exam.

You can also import students from a file, pasted rows or a Google Sheet, which can carry their
preferences and seats too. See [Importing students from a file or sheet](#importing-students-from-a-file-or-sheet).

Use the search box to find students by name, email or student ID. Click the pencil on a student's row to
edit them, or the **Delete Students** icon (the trash can) to remove students by email.

## Step 6: Set student preferences

The app assigns each student a seat that has every attribute the student *wants* and none of the
attributes the student *avoids*. Attributes are the columns of the room sheet, such as `lefty`, `aisle`
or `front`, and a room's alternate-seating layouts (such as `AlternateSeating1`) work the same way.

The app's student list is the one record of these preferences: imports and edits all update it. A
student is identified by their bCourses ID, so importing the same student again updates them
rather than adding them twice.

**To edit several students at once**, click the **Edit All Students** icon (the pencil at the top).
Enter their emails, one per line or separated by commas, or check **Edit All**. Then fill in:

- **New Wants** and **New Avoids**: attributes, separated by commas. For a student who should avoid
  right-handed and broken seats, enter `righty,broken` under **New Avoids**.
- **New Room Wants** and **New Room Avoids**: the rooms a student must or must not be seated in, for an
  exam held in more than one room. See [Room preferences](#room-preferences).

![Update profile for multiple students page](https://github.com/berkeley-cdss/seating/assets/82516689/19ba060f-0894-41ce-a1a9-a165949ab478)

Click **Make edits**. These **replace** the students' preferences rather than adding to them, and a
student whose preferences change loses their seat, so assign seats again afterwards.

**To edit one student**, click the pencil on their row. The page is the same, for that student only, and
also lets you change their email.

![Students page showing each student's wants and avoids](https://github.com/berkeley-cdss/seating/assets/82516689/a883242d-139a-4fdc-a0e5-ed2b0d4153d0)

To collect preferences from students, a Google Form with checkboxes works well. For a large class, put
the answers in a sheet and [import it](#importing-students-from-a-file-or-sheet) rather than editing
students one at a time: [export](#exporting-students) the students, add a column for each attribute, and
import the file again.

> [!IMPORTANT]
> **For alternate seating, every student must want the layout.** Give each student the layout's name as
> a want, spelled as in the room sheet (such as `AlternateSeating1`). A student without it can be seated
> anywhere in the room.

## Step 7: Assign seats

When your rooms and students are ready, click the **Assign** icon (the clipboard) on the students page,
then **Assign students without assignments**. This seats every student who doesn't have a seat yet. **Reassign all assignments**
gives everyone a new seat, and **Delete all assignments** unseats everyone.

If the exam's rooms don't have enough seats for some students' preferences, the app seats no one and
shows a warning ending "Seat with such preference does not exist or runs out". The warning names those
students and the preference it couldn't meet. For example, if a student wants a `lefty` seat and every
seat in the exam's rooms is right-handed, there is nowhere to put them.

To fix it, do one of these, then click **Assign students without assignments** again:

- Add a room that has the seats you need. Open a room's seat map to see which attributes its seats
  have.
- Change the students' preferences, if the preference isn't needed or was entered by mistake.
- Make a separate arrangement for those students, and seat them by hand (below).

To seat one student by hand, click the **Assign** icon on their row. Click a seat in the chart (or type
its ID), and check **Ignore Restrictions?** to seat them somewhere that doesn't match their preferences.
Leave the seat blank to give them any seat that fits.

## Step 8: Email students

Click the **Email** icon (the envelope) on the students page to tell every seated student where they
sit. Students already emailed about their current seat, and students without a seat, are left out; the
page says how many, and lets you include those already emailed.

- **FROM** is the app's own address, which every email is sent from.
- **REPLY-TO** is where replies go, such as your course's email.
- **CC** and **BCC** go on every email: copy an instructor or the course inbox to keep a record of what
  was sent.
- **Subject** and **Message** are plain text. A blank line starts a new paragraph, and links become
  clickable. Variables in double braces, such as `{{ROOM}}` and `{{SEAT}}`, are filled in for each
  student; the page lists them all.

Under **Preview and send a test**, pick a student to see the email they would get, and send it to
yourself to check it. A test isn't sent to the student or copied to anyone.

Click **Send to students**. The app sends the emails in batches and shows its progress: keep the page
open until it finishes. Each student is marked as emailed once their email is sent, so if something goes
wrong part way, sending again only emails the students who didn't get one.

To email one student, for example after changing their seat, click the envelope on their row.

## Step 9: Show the seat map

Open a room from the **Rooms** menu to see its seat map. You can project it during the exam.
**Proctor view** shows the room from the front, as proctors see it, and **Student view** from the seats.

![Seat map of Evans 10 with assigned seats](https://github.com/berkeley-cdss/seating/assets/82516689/b7626eeb-adde-4ea2-8395-25a448fc2bb0)

Each seat also has its own page, which highlights it in the room. This is the link students get in their
email (`{{URL}}`). The **public seat url** column of the [export](#exporting-students) has every
student's link.

That's the whole process. The rest of this guide covers importing and exporting in more detail.

## Importing students from a file or sheet

On the **Add/Update Students** page, give one of:

- a CSV, TSV or Excel (`.xlsx`) file (an Excel file's first sheet is used),
- rows pasted straight from a spreadsheet, separated by commas or tabs, or
- a Google Sheet's link and tab name. Share the sheet with the address shown on the page, as a Viewer:
  it doesn't have to be public.

Then click **Import**.

The first row names the columns, in any order and in any case:

- **Required:** `bcourses id`, `email` and `name`. The bCourses ID is the student's bCourses user ID. The
  column may also be called `canvas id`, as older exports call it. The bCourses roster import and the [export](#exporting-students)
  fill it in for you.
- **Optional:** `student id`.
- **Preferences:** one column per attribute, such as `lefty`. `true` means the student wants it,
  `false` means they avoid it, and blank means no preference. A `room:<room id>` column does the same
  for a room (see [Room preferences](#room-preferences)).
- **Seats:** `seat id`, or `session name` and `seat name`, to import seats you have already assigned.

The other columns of the [export](#exporting-students) (`emailed`, `room id`, `public seat url`) are
reserved, so they can't be used as preference names.

For example:

| bcourses id | email | name | student id | lefty | front | room:23 |
| --- | --- | --- | --- | --- | --- | --- |
| 1234567 | oski@berkeley.edu | Oski Bear | 3030000001 | true | | |
| 1234568 | ada@berkeley.edu | Ada Lovelace | 3030000002 | | false | |
| 1234569 | alan@berkeley.edu | Alan Turing | 3030000003 | | | true |

Oski wants a left-handed seat, Ada avoids the front, and Alan must sit in the exam's room with ID 23
(see [Room preferences](#room-preferences)). Blank cells are no preference.

## Import options

When you import students who are already in the exam, the options decide what happens to their data.
Students are matched by bCourses ID.

| Option | Choices |
| --- | --- |
| **Unseat students whose seat no longer fits their updated preferences** | Checked (the default), a student whose new preferences rule out their seat loses it. Unchecked, they keep it. |
| **Seats listed in the import** | Use the seat only if it fits the student's preferences (the default), always use it, or ignore it. Not used by the bCourses roster import, which has no seats. |
| **Name, email and student ID of students already in this exam** | Merge: take the import's values, but keep the old value where the import is blank (the default). Replace: take the import's values, blanks included. Keep: don't change them. |
| **Preferences of students already in this exam** | The same three choices as above. Merge is the default, because the bCourses roster has no preferences, so replacing would clear them all. |
| **Students in the import but not yet in this exam** | Add them (the default), or skip them. |
| **Students in this exam but not in the import** | Keep them (the default), or remove them and their seats. With the bCourses roster, removing drops students who have left the course in bCourses, along with anyone added another way who isn't in the roster. |

## Room sheet format

Each row of a room sheet is a seat. The columns:

- `row` and `seat` (required) name the seat: row `A` and seat `1` is seat `A1`.
- `x` and `y` (optional) place the seat in the chart. Without them, seats are drawn one after another
  in the order listed, and each new `row` starts a new line.
- Every other column is an attribute, such as `lefty`, `aisle` or `AlternateSeating1`. `TRUE` means the
  seat has it; anything else, including blank, means it doesn't.

For example:

| row | seat | x | y | lefty | aisle | AlternateSeating1 | count |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | 1 | | | TRUE | TRUE | TRUE | |
| A | 2 | | | | | | |
| A | 3 | | | | TRUE | TRUE | |
| B | 1 | 0.5 | | | TRUE | | |
| B | 2 | | | | | TRUE | |
| | | | | TRUE | | | 4 |

Row A is drawn left to right, and row B on the next line, shifted half a seat to the right. A1 is a
left-handed aisle seat. A1, A3 and B2 make up the `AlternateSeating1` layout. The last row adds four
movable left-handed seats.

These rows describe *fixed* seats, which have a name and a place in the seat map. A room can also have
*movable* seats (loose chairs), which have neither but can still be assigned. For those, leave `row` and
`seat` blank, put the number of such seats in a `count` column, and mark their attributes.

The [Room Preview](layout-preview.md) explains which columns are attributes and which are
layouts, and shows a sheet's seat map before you import it.

If you map a new room, consider adding it to the
[standard room sheet](https://docs.google.com/spreadsheets/d/16a1uZJl54A5_J2XpyzIBblH7LPlFCKc5Cx86CFTbZTA)
so other courses can use it.

## Exporting students

The **Export** icon (the download arrow) on the students page downloads the exam's students as a CSV
file. Importing that file **into the same exam** brings back exactly what was exported: names,
preferences and seats.

The file has these columns, then one per preference:

`name`, `email`, `student id`, `bcourses id`, `session name`, `seat name`, `emailed`, `room id`,
`seat id`, `public seat url`

`session name`, `seat name` and `public seat url` are there for you to read.

## Room preferences

For an exam in more than one room or session, you can keep some students in a particular room: for
example, every student with DSP accommodations in the DSP room. Set the students' **New Room Wants** or
**New Room Avoids** when [editing them](#step-6-set-student-preferences).

![Update profile page with room preferences selected](https://github.com/berkeley-cdss/seating/assets/82516689/5066949b-9370-487b-8c64-89ce806091e9)

In an imported file, use a `room:<room id>` column instead. A room's ID is the number at the end of its
address: the room at `.../exams/midterm_1/rooms/23/` has ID 23. To keep a student out of that room, add
a `room:23` column and put `false` in their row.

If you delete a room that students want, the students page offers to remove it from their preferences: a
student who only wants deleted rooms can't be seated.
