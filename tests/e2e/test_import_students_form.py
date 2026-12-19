from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from server.models import db, Student

IMPORT_URL = 'http://localhost:5000/offerings/1234567/exams/midterm1/students/import/'
ROWS = 'bcourses id\temail\tname\n777777\tnew@berkeley.edu\tNew Student\n'


def _submit(driver, button='import-submit', error='import-source-error'):
    driver.find_element(By.ID, button).click()
    return driver.find_element(By.ID, error).text


def test_import_form_takes_exactly_one_source(get_authed_driver, seeded_db):
    driver = get_authed_driver("123456")
    driver.get(IMPORT_URL)

    assert _submit(driver) == 'Choose a file, paste rows or link a Google Sheet.'
    assert driver.current_url == IMPORT_URL

    # as if pasted: typing a tab would move the focus out of the box instead
    driver.execute_script("document.getElementById('import_text').value = arguments[0]", ROWS)
    driver.find_element(By.ID, 'import_sheet_url').send_keys('https://docs.google.com/spreadsheets/d/abc/edit')
    assert _submit(driver) == 'Choose only one: a file, pasted rows or a Google Sheet link.'
    assert driver.current_url == IMPORT_URL
    # the bCourses roster button imports none of them: likely a wrong click. It says so next to itself
    assert _submit(driver, 'import-canvas-roster', 'roster-error') == \
        "Importing the bCourses roster doesn't use a file, pasted rows or a sheet link: clear them, or choose Import."
    assert driver.find_element(By.ID, 'import-source-error').text == ''
    assert driver.current_url == IMPORT_URL

    # pasted rows alone, tab separated as copied out of a spreadsheet, are imported
    driver.find_element(By.ID, 'import_sheet_url').clear()
    driver.find_element(By.ID, 'import-submit').click()
    WebDriverWait(driver, 10).until(lambda d: d.current_url.endswith('/students/'))
    assert 'Import done. 1 new students' in driver.find_element(By.TAG_NAME, 'body').text
    db.session.commit()  # end the test's transaction to see the server's writes
    assert Student.query.filter_by(exam_id=1, canvas_id='777777').count() == 1


def test_enter_in_a_text_field_imports_rather_than_taking_the_bcourses_roster(get_authed_driver, seeded_db):
    driver = get_authed_driver("123456")
    driver.get(IMPORT_URL)

    # Enter with no source is the Import button's check, not the roster's
    driver.find_element(By.ID, 'import_sheet_range').send_keys('Sheet1\n')
    assert driver.find_element(By.ID, 'import-source-error').text == \
        'Choose a file, paste rows or link a Google Sheet.'
    assert driver.find_element(By.ID, 'roster-error').text == ''
    assert driver.current_url == IMPORT_URL

    # and with a source, Enter imports it
    driver.execute_script("document.getElementById('import_text').value = arguments[0]", ROWS)
    driver.find_element(By.ID, 'import_sheet_range').send_keys('\n')
    WebDriverWait(driver, 10).until(lambda d: d.current_url.endswith('/students/'))
    assert 'Import done. 1 new students' in driver.find_element(By.TAG_NAME, 'body').text
