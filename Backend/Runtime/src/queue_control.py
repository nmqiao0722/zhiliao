"""Terminal Ctrl+backslash requests cancellation without terminating the bot."""
from threading import Event
CLEAR_REQUEST = Event()
class ClearRequested(BaseException):
    pass
