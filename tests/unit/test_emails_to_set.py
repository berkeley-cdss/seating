import pytest

from server.utils.misc import emails_to_set


@pytest.mark.parametrize('text', [
    'a@x.edu,b@x.edu',
    'a@x.edu, b@x.edu',
    'a@x.edu\nb@x.edu',
    'a@x.edu\r\nb@x.edu\r\n',
    'a@x.edu; b@x.edu',
    '  A@X.edu \t b@x.EDU ,, ',
])
def test_splits_on_commas_semicolons_and_whitespace(text):
    assert emails_to_set(text) == {'a@x.edu', 'b@x.edu'}


@pytest.mark.parametrize('text', ['', None, ' \n, ;'])
def test_nothing_entered_is_no_emails(text):
    assert emails_to_set(text) == set()
