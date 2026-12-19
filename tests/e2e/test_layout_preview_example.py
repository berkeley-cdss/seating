from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

PREVIEW_URL = 'http://localhost:5000/layouts/preview/'


def test_example_button_previews_the_example_room(get_authed_driver, seeded_db):
    driver = get_authed_driver("123456")
    driver.get(PREVIEW_URL)
    driver.find_element(By.ID, 'layout-load-sample').click()
    # one click shows the example's seat map: no second button to press
    WebDriverWait(driver, 10).until(lambda d: d.find_elements(By.ID, 'layout-mode-toggle'))
    assert len(driver.find_elements(By.CSS_SELECTOR, 'button.layout-seat')) == 17
    # the example's rows are still there, shown and ready to edit and preview again
    textarea = driver.find_element(By.ID, 'layout-csv-text')
    assert textarea.is_displayed()
    assert textarea.get_attribute('value').startswith('Row,Seat,X,Y')
    driver.execute_script("arguments[0].value = arguments[0].value.split('\\nB,1')[0] + '\\n'", textarea)
    driver.find_element(By.ID, 'submit').click()
    WebDriverWait(driver, 10).until(lambda d: len(d.find_elements(By.CSS_SELECTOR, 'button.layout-seat')) == 8)
    toggle = driver.find_element(By.ID, 'layout-mode-toggle')
    assert toggle.text == 'Create new layout'
    toggle.click()
    assert toggle.text == 'Done editing'
