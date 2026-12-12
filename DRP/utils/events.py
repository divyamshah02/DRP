"""A tiny in-process event bus so one module can react to another without importing it.

A module announces what happened with emit(); modules that care (for example Finance, which
posts journal entries) register a handler with on(). Handlers run inside the caller's
database transaction, so a business action and its follow-up either both happen or neither does.
"""
from collections import defaultdict

_handlers = defaultdict(list)


def on(event):
    def register(handler):
        _handlers[event].append(handler)
        return handler
    return register


def emit(event, **payload):
    for handler in _handlers[event]:
        handler(**payload)
