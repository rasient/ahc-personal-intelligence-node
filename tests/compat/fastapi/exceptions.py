class RequestValidationError(Exception):
    def __init__(self, errors):
        super().__init__("validation error")
        self._errors = errors

    def errors(self):
        return self._errors
