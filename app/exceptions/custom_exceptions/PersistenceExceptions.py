"""
Base exception for expected persistence service failures.
"""
class PersistenceError(Exception):
    pass


"""
Raised when a requested research session does not exist.
"""
class SessionNotFoundError(PersistenceError):
    pass


"""
Raised when a requested execution does not exist.
"""
class ExecutionNotFoundError(PersistenceError):
    pass


"""
Raised when an execution cannot make the requested status transition.
"""
class ExecutionStateError(PersistenceError):
    pass
