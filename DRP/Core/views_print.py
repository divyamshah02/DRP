"""PDF of a printable document. The on-screen print view lives in FrontEnd and uses the same HTML."""
from django.http import HttpResponse
from rest_framework import viewsets

from AccessControl.services import require_organization
from utils.decorators import authorize, handle_exceptions

from . import printing


class PrintViewSet(viewsets.ViewSet):
    @handle_exceptions
    def pdf(self, request, doc_type, pk):
        denied = authorize(request)
        if denied:
            return denied
        logo = request.query_params.get('logo')
        html, structure = printing.render_document(
            request.user, require_organization(request.user), doc_type, pk, layout=request.query_params.get('layout'),
            show_logo=None if logo is None else logo == '1', pdf=True)
        response = HttpResponse(printing.to_pdf(html), content_type='application/pdf')
        disposition = 'attachment' if request.query_params.get('download') else 'inline'
        response['Content-Disposition'] = f'{disposition}; filename="{structure["number"]}.pdf"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response
