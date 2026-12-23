"""
The room import page lists the standard room sheet's rooms from Google Sheets. When it can't (no sheet
set up, the sheet not shared, Google down), the page still works for the other ways to import a room.
"""
import re

import pytest

import server.views
from server.models import Room
from server.typings.exception import GcpError

IMPORT_URL = '/offerings/1234567/exams/midterm1/rooms/import/'
STANDARD_URL = f'{IMPORT_URL}from_standard_sheet/'
SHEET_URL = 'https://docs.google.com/spreadsheets/d/standard/edit'

pytestmark = pytest.mark.app_config(WTF_CSRF_ENABLED=False, STANDARD_ROOM_SHEET_URL=SHEET_URL)


@pytest.fixture
def staff(seeded_db, login_as):
    return login_as(1)


def tabs_fail_with(monkeypatch, error):
    def get_spreadsheet_tabs(url):
        raise error
    monkeypatch.setattr(server.views, 'get_spreadsheet_tabs', get_spreadsheet_tabs)


def assert_other_imports_offered(page):
    assert 'Import from CSV upload' in page and 'Create new room' in page and 'Google Sheet URL' in page


def test_the_page_lists_the_standard_sheet_rooms(staff, monkeypatch):
    monkeypatch.setattr(server.views, 'get_spreadsheet_tabs', lambda url: ['Cory 277', 'Wheeler 150'])
    page = staff.get(IMPORT_URL).get_data(as_text=True)
    assert 'Cory 277' in page and 'Wheeler 150' in page
    assert "Couldn" not in page


@pytest.mark.app_config(STANDARD_ROOM_SHEET_URL=None)
def test_the_page_works_without_a_standard_sheet(staff, monkeypatch):
    tabs_fail_with(monkeypatch, AssertionError('Google should not be asked without a sheet'))
    response = staff.get(IMPORT_URL)
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'No standard room sheet is set up for Seating' in page
    assert 'Standard room sheet URL' not in page
    assert_other_imports_offered(page)


def test_the_page_works_when_google_refuses(staff, monkeypatch):
    tabs_fail_with(monkeypatch, GcpError('The caller does not have permission'))
    response = staff.get(IMPORT_URL)
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'read the standard room sheet (The caller does not have permission)' in page
    assert_other_imports_offered(page)


def test_the_page_works_when_google_fails_unexpectedly(staff, monkeypatch):
    tabs_fail_with(monkeypatch, OSError('connection reset by 10.0.0.1'))
    response = staff.get(IMPORT_URL)
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert re.search(r'read the standard room sheet due to an unexpected error \(ref [0-9a-f]{8}\)', page)
    assert '10.0.0.1' not in page
    assert_other_imports_offered(page)


def test_importing_from_the_standard_sheet_says_why_it_cannot(staff, monkeypatch):
    tabs_fail_with(monkeypatch, GcpError('The caller does not have permission'))
    response = staff.post(STANDARD_URL, data={'rooms': ['Cory 277'], 'submit': 'y'})
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    # shown once as the error, and again in place of the standard room sheet's rooms
    assert page.count('read the standard room sheet (The caller does not have permission)') == 2
    assert 'Not a valid choice' not in page
    assert Room.query.filter_by(exam_id=1, display_name='Cory 277').count() == 0
