"""Document management: a company library plus files attached to records (invoices, orders, assets...).

Every upload is a version of a file, so replacing a document keeps the old copy. Files are stored under
random names and only ever served through an authenticated download that forces a save, never inline."""
import os
import re

from django.db import transaction
from django.urls import Resolver404, resolve

from AccessControl.services import apply_scope, get_scope, has_permission
from AccessControl.constants import SCOPE_ORGANIZATION
from utils.doc_views import DocumentViewSet
from utils.exceptions import ServiceError

from .models import FileVersion, StoredFile

MAX_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.doc', '.docx', '.xls', '.xlsx', '.csv', '.txt', '.ppt', '.pptx', '.zip'}
TASK_LINK = 'core-api/tasks'
LINK_TYPE = re.compile(r'^[a-z][a-z-]*-api/[a-z][a-z-]*$')
SAFE_URL = re.compile(r'^/[A-Za-z0-9/_\-?=&%.]*$')


# ---------------------------------------------------------------------------
# What a file can be attached to
# ---------------------------------------------------------------------------
def resolve_link(link_type):
    """(model, view permission, owner field) for an API path such as "sales-api/invoices", or None.
    Found from the views themselves, so every document type with an API can take attachments."""
    if not LINK_TYPE.match(link_type or ''):
        return None
    try:
        match = resolve(f'/{link_type}/1/')
    except Resolver404:
        return None
    view = getattr(match.func, 'cls', None)
    if view is None:
        return None
    if issubclass(view, DocumentViewSet) and view.model is not None:
        return view.model, f'{view.permission}.view', 'created_by'
    model, permission = getattr(view, 'model', None), getattr(view, 'view_permission', None)
    if isinstance(permission, (list, tuple)):         # several permissions can read it: the first is the main one
        permission = permission[0] if permission else None
    if model is not None and permission and hasattr(model, 'organization'):
        return model, permission, None
    return None


def linked_record(user, organization, link_type, link_id):
    """The record, when the user is allowed to see it. Raises 404 otherwise, so ids cannot be probed."""
    target = resolve_link(link_type)
    if target is None or not link_id:
        raise ServiceError('That record cannot take attachments.', 404)
    model, permission, owner = target
    queryset = model.objects.filter(organization=organization, pk=link_id)
    queryset = apply_scope(user, queryset, permission, owner_field=owner, branch_field=None, department_field=None)
    if hasattr(model, 'visible_for'):                 # records that are private to the people involved (tasks)
        queryset = model.visible_for(user, queryset)
    record = queryset.first()
    if record is None:
        raise ServiceError('Record not found.', 404)
    return record


def record_label(record):
    """How a record is named in lists: its number, or its code and name."""
    if getattr(record, 'number', None):
        return record.number[:120]
    name = getattr(record, 'full_name', None) or getattr(record, 'name', None) or ''
    code = getattr(record, 'code', None) or getattr(record, 'sku', None) or ''
    return (f'{code} · {name}' if code and name else code or name or str(record))[:120]


def visible_files(user, organization):
    """The library: files with no record, plus attachments of record types this user may see in full."""
    queryset = StoredFile.objects.filter(organization=organization)
    allowed = []
    for link_type in set(queryset.exclude(link_type='').values_list('link_type', flat=True)):
        target = resolve_link(link_type)
        if target and not hasattr(target[0], 'visible_for') and get_scope(user, target[1]) == SCOPE_ORGANIZATION:
            allowed.append(link_type)
    from django.db.models import Q
    return queryset.filter(Q(link_type='') | Q(link_type__in=allowed))


def files_for_record(user, organization, link_type, link_id):
    linked_record(user, organization, link_type, link_id)
    return StoredFile.objects.filter(organization=organization, link_type=link_type, link_id=link_id)


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------
def _check_upload(upload):
    if upload is None:
        raise ServiceError('Choose a file to upload.')
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ServiceError('That kind of file is not allowed. Use a PDF, image, Word, Excel, PowerPoint, text, CSV or zip file.')
    if upload.size > MAX_BYTES:
        raise ServiceError('The file is larger than 10 MB.')
    if upload.size == 0:
        raise ServiceError('The file is empty.')


def _add_version(stored, user, upload, note=''):
    number = (stored.versions.first().number if stored.versions.exists() else 0) + 1
    version = FileVersion(stored_file=stored, number=number, original_name=os.path.basename(upload.name)[:255],
                          content_type=(upload.content_type or '')[:100], size=upload.size, note=note[:255], uploaded_by=user)
    version.file.save(upload.name, upload, save=False)
    version.save()
    stored.current_version = number
    stored.save(update_fields=['current_version', 'updated_at'])
    return version


@transaction.atomic
def upload_file(organization, user, data, upload):
    if data.get('link_type') != TASK_LINK and not has_permission(user, 'core.document.upload'):
        raise ServiceError('You do not have permission to upload documents.', 403)
    _check_upload(upload)
    link_type, link_id, label, url = '', None, '', ''
    if data.get('link_type'):
        record = linked_record(user, organization, data['link_type'], int(data.get('link_id') or 0))
        link_type, link_id, label = data['link_type'], record.pk, record_label(record)
        url = data.get('link_url') or ''
        url = url if SAFE_URL.match(url) and not url.startswith('//') else ''
    title = (data.get('title') or os.path.splitext(os.path.basename(upload.name))[0]).strip()[:200]
    stored = StoredFile.objects.create(
        organization=organization, title=title, description=(data.get('description') or '')[:500], category=(data.get('category') or '').strip()[:80],
        link_type=link_type, link_id=link_id, link_label=label, link_url=url, uploaded_by=user)
    _add_version(stored, user, upload, 'First version')
    return stored


@transaction.atomic
def upload_version(stored, user, upload, note=''):
    if stored.link_type != TASK_LINK and not has_permission(user, 'core.document.upload'):
        raise ServiceError('You do not have permission to upload documents.', 403)
    _check_upload(upload)
    stored = StoredFile.objects.select_for_update().get(pk=stored.pk)
    _add_version(stored, user, upload, note)
    return stored


def update_file(stored, user, data):
    if stored.uploaded_by_id != user.pk and not has_permission(user, 'core.document.manage'):
        raise ServiceError('Only the person who uploaded it can change it.', 403)
    if 'title' in data:
        title = (data['title'] or '').strip()
        if not title:
            raise ServiceError('Give the document a title.')
        stored.title = title[:200]
    if 'description' in data:
        stored.description = (data['description'] or '')[:500]
    if 'category' in data:
        stored.category = (data['category'] or '').strip()[:80]
    stored.save()
    return stored


@transaction.atomic
def delete_file(stored, user):
    if stored.uploaded_by_id != user.pk and not has_permission(user, 'core.document.manage'):
        raise ServiceError('Only the person who uploaded it can delete it.', 403)
    versions = list(stored.versions.all())
    stored.delete()
    for version in versions:
        version.file.delete(save=False)
