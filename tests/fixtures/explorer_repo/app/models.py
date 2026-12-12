class Base:
    pass


class User(Base):
    def save(self):
        return helper(self)


def helper(obj):
    return obj
