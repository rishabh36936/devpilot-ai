from app.service import make


def test_make():
    assert make() is not None
