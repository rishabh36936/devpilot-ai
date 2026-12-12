import app.util
from app.models import User


def make():
    return User()


def unused_fn():
    return app.util.noop()
