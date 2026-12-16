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



"""
Raised when the requested artifact metadata does not exist.
"""
class ArtifactNotFoundError(PersistenceError):
    pass


"""
Raised when the artifact file is missing or its storage reference is unsafe.
"""
class ArtifactFileNotFoundError(PersistenceError):
    pass
