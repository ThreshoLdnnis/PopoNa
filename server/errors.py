class ApiError(Exception):
    """Public error code. Provider details and credentials stay out of HTTP responses."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code
