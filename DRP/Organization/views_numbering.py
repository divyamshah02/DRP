from rest_framework import viewsets

from AccessControl.services import get_enabled_module_keys, require_organization
from utils.decorators import authorize, handle_exceptions
from utils.pagination import paginate
from utils.responses import api_error, api_response

from . import numbering
from .models import Branch, NumberingRule


def _row(organization, doc_type, rule):
    item = numbering.NUMBERED[doc_type]
    branch_id = rule.branch_id if rule else None
    style, _ = numbering.effective_style(organization, doc_type, branch_id) if rule is None else (
        dict(prefix=rule.prefix, suffix=rule.suffix, separator=rule.separator, include_year=rule.include_year,
             restart_yearly=rule.restart_yearly, width=rule.width), rule)
    last = numbering.counter_value(organization, doc_type, style, branch_id)
    return {
        'id': rule.pk if rule else None, 'doc_type': doc_type, 'label': item.label, 'module': item.module,
        'branch': branch_id, 'scope': rule.branch.name if rule and rule.branch_id else 'All branches', 'custom': rule is not None,
        **style, 'last_number': last, 'next_number': last + 1, 'example': numbering.example(style, last + 1),
    }


class NumberingViewSet(viewsets.ViewSet):
    """How document numbers look, for the whole company and for branches that need their own."""

    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'core.settings.view')
        if denied:
            return denied
        organization = require_organization(request.user)
        modules = get_enabled_module_keys(organization)
        rules = list(NumberingRule.objects.filter(organization=organization).select_related('branch'))
        search = (request.query_params.get('search') or '').strip().lower()
        rows = []
        for doc_type, item in numbering.NUMBERED.items():
            if item.module not in modules or (search and search not in item.label.lower()):
                continue
            company = next((r for r in rules if r.doc_type == doc_type and r.branch_id is None), None)
            rows.append(_row(organization, doc_type, company))
            rows.extend(_row(organization, doc_type, r) for r in rules if r.doc_type == doc_type and r.branch_id is not None)
        return api_response(data=paginate(request, rows, lambda page: list(page), default_size=100))

    def _rule(self, request, pk):
        return NumberingRule.objects.filter(organization=require_organization(request.user), pk=pk).select_related('branch').first()

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, 'core.settings.update')
        if denied:
            return denied
        organization = require_organization(request.user)
        rule = numbering.save_rule(organization, request.data)
        return api_response(data=_row(organization, rule.doc_type, rule), status_code=201)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, 'core.settings.update')
        if denied:
            return denied
        rule = self._rule(request, pk)
        if rule is None:
            return api_error('Numbering rule not found.', 404)
        rule = numbering.save_rule(rule.organization, request.data, rule)
        return api_response(data=_row(rule.organization, rule.doc_type, rule))

    @handle_exceptions
    def destroy(self, request, pk):
        denied = authorize(request, 'core.settings.update')
        if denied:
            return denied
        rule = self._rule(request, pk)
        if rule is None:
            return api_error('Numbering rule not found.', 404)
        numbering.reset_rule(rule)
        return api_response(data={'id': int(pk), 'reset': True})
