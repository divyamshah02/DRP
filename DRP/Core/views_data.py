"""Moving data in and out: Excel export of any table, and bulk import of master records."""
from django.http import HttpResponse
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

from AccessControl.services import require_organization
from utils.decorators import authorize, handle_exceptions
from utils.exceptions import ServiceError
from utils.responses import api_error, api_response

from . import importing
from .models import ImportJob

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
MAX_EXPORT_ROWS, MAX_EXPORT_COLUMNS = 20000, 80


def _download(content, filename):
    response = HttpResponse(content, content_type=XLSX)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'no-store'
    return response


def _job_data(job, with_rows=True):
    data = {'id': job.pk, 'kind': job.kind, 'status': job.status, 'file_name': job.original_name, 'total_rows': job.total_rows,
            'ready_rows': job.ready_rows, 'skipped_rows': sum(1 for r in job.results if r['status'] in ('skipped', 'failed')),
            'imported_rows': job.imported_rows}
    if with_rows:
        data['rows'] = [{k: v for k, v in r.items() if k != 'data'} for r in job.results]
    return data


class ExportViewSet(viewsets.ViewSet):
    """Turns rows the browser already holds into an Excel file. Nothing is read from the database here."""

    @action(detail=False, methods=['post'], url_path='xlsx')
    @handle_exceptions
    def xlsx(self, request):
        denied = authorize(request)
        if denied:
            return denied
        require_organization(request.user)
        columns, rows = request.data.get('columns'), request.data.get('rows')
        if not isinstance(columns, list) or not isinstance(rows, list) or not columns:
            return api_error('Nothing to export.')
        if len(rows) > MAX_EXPORT_ROWS or len(columns) > MAX_EXPORT_COLUMNS:
            return api_error(f'Exports are limited to {MAX_EXPORT_ROWS} rows.')
        rows = [r for r in rows if isinstance(r, list)]
        title = str(request.data.get('title') or 'Export')[:60]
        filename = ''.join(c if c.isalnum() or c in '-_' else '-' for c in title.lower())[:50] or 'export'
        return _download(importing.build_export(title, columns, rows), f'{filename}.xlsx')


class ImportViewSet(viewsets.ViewSet):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _job(self, request, pk):
        job = ImportJob.objects.filter(organization=require_organization(request.user), pk=pk, created_by=request.user).first()
        if job is None:
            raise ServiceError('Import not found.', 404)
        return job

    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'core.import.use')
        if denied:
            return denied
        types = [{'key': s.key, 'label': s.label, 'description': s.description,
                  'columns': [{'header': c.header, 'required': c.required, 'help': c.help, 'example': c.example} for c in s.columns]}
                 for s in importing.available(request.user)]
        return api_response(data={'types': types, 'max_rows': importing.MAX_ROWS})

    @action(detail=False, methods=['get'], url_path='template')
    @handle_exceptions
    def template(self, request):
        denied = authorize(request, 'core.import.use')
        if denied:
            return denied
        spec = importing.get_spec(request.query_params.get('type'), request.user)
        return _download(importing.build_template(spec), f'{spec.key}-import-template.xlsx')

    @action(detail=False, methods=['post'], url_path='check')
    @handle_exceptions
    def check(self, request):
        denied = authorize(request, 'core.import.use')
        if denied:
            return denied
        spec = importing.get_spec(request.data.get('type'), request.user)
        job = importing.check_file(require_organization(request.user), request, spec, request.FILES.get('file'))
        return api_response(data=_job_data(job))

    @action(detail=True, methods=['post'], url_path='import')
    @handle_exceptions
    def run(self, request, pk):
        denied = authorize(request, 'core.import.use')
        if denied:
            return denied
        job = importing.run_import(self._job(request, pk), request)
        return api_response(data=_job_data(job))

    @action(detail=True, methods=['get'], url_path='report')
    @handle_exceptions
    def report(self, request, pk):
        denied = authorize(request, 'core.import.use')
        if denied:
            return denied
        job = self._job(request, pk)
        return _download(importing.build_report(job), f'{job.kind}-import-report.xlsx')
