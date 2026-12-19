"""
The navbar links to the offerings page only for signed-in users: signed out, it would only send them to sign in.
"""
OFFERINGS_LINK = '<a class="nav-link" href="/">Offerings</a>'


def test_signed_out_users_see_no_offerings_link(seeded_db, client):
    page = client.get('/').get_data(as_text=True)
    assert OFFERINGS_LINK not in page
    assert '>Log in</a>' in page


def test_signed_in_users_see_the_offerings_link(seeded_db, login_as):
    page = login_as(1).get('/offerings').get_data(as_text=True)
    assert OFFERINGS_LINK in page
