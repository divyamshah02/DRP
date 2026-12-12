"""How a module asks the approval workflow whether an action needs sign-off first.

A module calls gate() at the start of an action that a workflow may protect (approving an
order, posting a bill...). The Core app, which owns the workflows, registers what gate() does.
With no workflow configured, or Core not installed, gate() does nothing."""

_gates = []
_checks = []


def register(gate, applies):
    _gates.append(gate)
    _checks.append(applies)


def gate(doc_type, document, user):
    """Raises ServiceError when a workflow applies to the document and has not approved it yet."""
    for handler in _gates:
        handler(doc_type, document, user)


def requires_approval(doc_type, document):
    """True when an active workflow covers this document."""
    return any(check(doc_type, document) for check in _checks)
