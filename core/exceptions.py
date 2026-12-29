class InvalidAction(Exception):
    pass


class Pause(Exception):
    pass


class ValidationError(ValueError):
    """Only schema-owned paths and fixed rule names are safe to log."""

    def __init__(self, path, rule):
        self.path = path
        self.rule = rule
        super().__init__(rule)
