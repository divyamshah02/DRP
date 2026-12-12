"""The request being handled, for code deep in a service that needs to know who is acting (audit log, numbering)."""
import contextvars

current_request = contextvars.ContextVar('drp_current_request', default=None)
