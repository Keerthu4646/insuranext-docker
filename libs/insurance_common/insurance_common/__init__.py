"""Shared platform library for the insurance microservices.

Every service depends on this package for cross-cutting concerns only (security, events,
audit, errors, observability). Domain logic must never live here.
"""

__version__ = "1.0.0"
