"""Bulk import from Excel.

  1. The user downloads a template for what they want to import (items, vendors, customers, employees).
  2. They fill it in and upload it. The file is CHECKED row by row and nothing is saved yet. Every row gets
     a result, and a row that cannot be imported says what is wrong and how to fix it.
  3. Rows that are ready are IMPORTED. Rows with problems are skipped, and a report lists them.

Rows are saved through the same serializers as the normal screens, so every rule that applies when
typing a record by hand applies here too. Each row is saved on its own, so one bad row never stops the rest."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Callable, Tuple

from django.core.files.base import ContentFile
from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from AccessControl.services import has_permission
from utils.exceptions import ServiceError

from .models import ImportJob

MAX_ROWS = 2000
MAX_BYTES = 5 * 1024 * 1024
YES, NO = {'yes', 'y', 'true', '1'}, {'no', 'n', 'false', '0'}


@dataclass
class Column:
    key: str
    header: str
    required: bool = False
    help: str = ''
    example: str = ''
    kind: str = 'text'                      # text, number, date, yesno, choice
    choices: Tuple = ()


@dataclass
class ImportSpec:
    key: str
    label: str
    description: str
    permission: str
    serializer: Callable                    # () -> serializer class (imported lazily)
    columns: list = field(default_factory=list)
    name_key: str = 'name'
    unique: Tuple = ()                      # columns that may appear only once in the file
    prepare: Callable = None                # (organization, request, values) -> (data, problems)


# ---------------------------------------------------------------------------
# What can be imported
# ---------------------------------------------------------------------------
def _lookup(model_path, organization, name, label, problems, header):
    """Finds a record of this organization by name; reports a problem when it does not exist."""
    from django.apps import apps
    if not name:
        return None
    record = apps.get_model(model_path).objects.filter(organization=organization, name__iexact=name).first()
    if record is None:
        problems.append((header, f'There is no {label} called "{name}".', f'Use the exact name of an existing {label}, or leave {header} empty.'))
    return record


def _prepare_item(organization, request, values):
    from Inventory.models import Category
    problems = []
    data = {k: v for k, v in values.items() if k != 'category' and v is not None}
    name = values.get('category')
    if name:
        category = Category.objects.filter(organization=organization, name__iexact=name).first()
        if category:
            data['category'] = category.pk
        else:
            data['category_new'] = name              # created when the row is imported
    for key in ('sale_price', 'reorder_level'):
        data.setdefault(key, 0)
    data.setdefault('unit', 'pcs')
    return data, problems


def _prepare_employee(organization, request, values):
    from HR.models import Employee
    from Organization.models import Branch, Department
    problems = []
    data = {k: v for k, v in values.items() if k not in ('department', 'branch', 'reporting_to_code') and v is not None}
    if values.get('department'):
        department = Department.objects.filter(organization=organization, name__iexact=values['department']).first()
        if department is None:
            problems.append(('Department', f'There is no department called "{values["department"]}".', 'Use the exact name of an existing department, or leave it empty.'))
        else:
            data['department'] = department.pk
    if values.get('branch'):
        branch = Branch.objects.filter(organization=organization, name__iexact=values['branch']).first()
        if branch is None:
            problems.append(('Branch', f'There is no branch called "{values["branch"]}".', 'Use the exact name of an existing branch, or leave it empty.'))
        else:
            data['branch'] = branch.pk
    if values.get('reporting_to_code'):
        boss = Employee.objects.filter(organization=organization, code__iexact=values['reporting_to_code']).first()
        if boss is None:
            problems.append(('Reports to (employee code)', f'There is no employee with code "{values["reporting_to_code"]}".', 'Use the code of an existing employee, or leave it empty.'))
        else:
            data['reporting_to'] = boss.pk
    if 'basic_salary' in data and not has_permission(request.user, 'hr.salary.view'):
        data.pop('basic_salary')
        problems.append(('Monthly salary', 'You are not allowed to set salaries.', 'Remove the salary column, or ask someone who can see salaries to import it.'))
    return data, problems


def _specs():
    from Inventory.serializers import ItemSerializer
    from Procurement.serializers import VendorSerializer
    from Sales.serializers import CustomerSerializer
    from HR.serializers import EmployeeSerializer

    party = [
        Column('code', 'Code', help='Leave empty to number it automatically.', example='V-0100'),
        Column('name', 'Name', True, 'The company or person.', 'Apex Packaging Co'),
        Column('email', 'Email', help='One email address.', example='orders@apex.example'),
        Column('phone', 'Phone', example='+1 555 0100'),
        Column('address', 'Address', example='12 Dock Road, Springfield'),
        Column('tax_number', 'Tax number', example='TAX-12345'),
        Column('payment_terms_days', 'Payment terms (days)', kind='number', help='Whole days, such as 30.', example='30'),
        Column('notes', 'Notes'),
    ]
    customer_columns = party[:5] + [Column('shipping_address', 'Shipping address')] + party[5:]
    return {s.key: s for s in [
        ImportSpec('items', 'Items', 'Stock items with their unit, price and reorder level.', 'inventory.item.manage', lambda: ItemSerializer,
                   [Column('sku', 'SKU', True, 'Your own code for the item. Must be unique.', 'BOLT-M8'),
                    Column('name', 'Name', True, 'What the item is called.', 'Hex bolt M8'),
                    Column('category', 'Category', help='A category name. It is created when it does not exist yet.', example='Fasteners'),
                    Column('unit', 'Unit', help='Defaults to pcs.', example='pcs'),
                    Column('sale_price', 'Selling price', kind='number', help='A number without a currency symbol.', example='0.25'),
                    Column('reorder_level', 'Reorder level', kind='number', help='Warn when stock falls to this number.', example='500'),
                    Column('track_batches', 'Track batches', kind='yesno', help='Yes or No. Defaults to No.', example='No'),
                    Column('description', 'Description')],
                   unique=('sku',), prepare=_prepare_item),
        ImportSpec('vendors', 'Vendors', 'Suppliers you buy from.', 'procurement.vendor.manage', lambda: VendorSerializer, party, unique=('code', 'email')),
        ImportSpec('customers', 'Customers', 'People and companies you sell to.', 'sales.customer.manage', lambda: CustomerSerializer, customer_columns,
                   unique=('code', 'email')),
        ImportSpec('employees', 'Employees', 'People on your payroll. Everything but the name and hire date is optional.', 'hr.employee.manage',
                   lambda: EmployeeSerializer,
                   [Column('code', 'Employee code', help='Leave empty to number it automatically.', example='E-0100'),
                    Column('first_name', 'First name', True, example='Maya'),
                    Column('last_name', 'Last name', example='Patel'),
                    Column('email', 'Email', example='maya@example.com'),
                    Column('phone', 'Phone', example='+1 555 0101'),
                    Column('hire_date', 'Hire date', True, 'The first day of work.', kind='date', example='2026-01-15'),
                    Column('designation', 'Job title', example='Machine operator'),
                    Column('employment_type', 'Employment type', kind='choice', choices=('Full time', 'Part time', 'Contract', 'Intern'),
                           help='Defaults to Full time.', example='Full time'),
                    Column('department', 'Department', help='The exact name of an existing department.', example='Production'),
                    Column('branch', 'Branch', help='The exact name of an existing branch.'),
                    Column('reporting_to_code', 'Reports to (employee code)', example='E-00001'),
                    Column('basic_salary', 'Monthly salary', kind='number', help='Only for people allowed to see salaries.', example='2500')],
                   name_key='first_name', unique=('code', 'email'), prepare=_prepare_employee),
    ]}


def available(user):
    return [s for s in _specs().values() if has_permission(user, s.permission)]


def get_spec(key, user):
    spec = _specs().get(key)
    if spec is None:
        raise ServiceError('Choose what you want to import.', 404)
    if not has_permission(user, 'core.import.use') or not has_permission(user, spec.permission):
        raise ServiceError('You do not have permission to import this.', 403)
    return spec


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------
HEADER_FILL = PatternFill('solid', fgColor='0E6B6B')
REQUIRED_FILL = PatternFill('solid', fgColor='B45309')


def build_template(spec):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Template'
    for index, column in enumerate(spec.columns, 1):
        cell = sheet.cell(row=1, column=index, value=column.header + (' *' if column.required else ''))
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = REQUIRED_FILL if column.required else HEADER_FILL
        cell.alignment = Alignment(vertical='center')
        sheet.column_dimensions[get_column_letter(index)].width = max(16, len(column.header) + 6)
        if column.kind in ('yesno', 'choice'):
            options = ('Yes', 'No') if column.kind == 'yesno' else column.choices
            validation = DataValidation(type='list', formula1='"' + ','.join(options) + '"', allow_blank=True)
            sheet.add_data_validation(validation)
            validation.add(f'{get_column_letter(index)}2:{get_column_letter(index)}{MAX_ROWS + 1}')
    sheet.freeze_panes = 'A2'
    guide = workbook.create_sheet('How to fill it in')
    guide.append(['Column', 'Required', 'What to enter', 'Example'])
    for cell in guide[1]:
        cell.font = Font(bold=True)
    for column in spec.columns:
        extra = f' One of: {", ".join(column.choices)}.' if column.choices else ''
        guide.append([column.header, 'Yes' if column.required else 'No', (column.help + extra).strip(), column.example])
    guide.append([])
    guide.append([f'Delete nothing from row 1. Fill in one record per row, starting at row 2. Up to {MAX_ROWS} rows.'])
    for letter, width in zip('ABCD', (28, 10, 70, 28)):
        guide.column_dimensions[letter].width = width
    out = BytesIO()
    workbook.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Reading the file
# ---------------------------------------------------------------------------
def _normal(text):
    return re.sub(r'[^a-z0-9]', '', str(text or '').lower().replace('*', ''))


def _read_rows(spec, content):
    """[(row number, {column key: raw cell})]. Raises ServiceError when the file is not usable."""
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise ServiceError('That file could not be read. Upload an Excel file (.xlsx), preferably the template.')
    sheet = workbook['Template'] if 'Template' in workbook.sheetnames else workbook.worksheets[0]
    iterator = sheet.iter_rows(values_only=True)
    header = next(iterator, None)
    if not header:
        raise ServiceError('The file is empty. Download the template and fill it in.')
    by_header = {_normal(c.header): c.key for c in spec.columns}
    positions = {}
    for index, title in enumerate(header):
        key = by_header.get(_normal(title))
        if key and key not in positions:
            positions[key] = index
    missing = [c.header for c in spec.columns if c.required and c.key not in positions]
    if missing:
        raise ServiceError('The column' + ('s ' if len(missing) > 1 else ' ') + ', '.join(missing) + ' ' + ('are' if len(missing) > 1 else 'is') +
                           ' missing from the first row. Use the template, and do not rename its columns.')
    rows = []
    for number, values in enumerate(iterator, start=2):
        cells = {key: (values[i] if i < len(values) else None) for key, i in positions.items()}
        if all(v is None or str(v).strip() == '' for v in cells.values()):
            continue
        rows.append((number, cells))
        if len(rows) > MAX_ROWS:
            raise ServiceError(f'The file has more than {MAX_ROWS} rows. Split it into smaller files.')
    if not rows:
        raise ServiceError('There are no rows to import. Fill in the template starting at row 2.')
    return rows


def _convert(column, raw, date_format):
    """(value, problem, fix) for one cell."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, None, None
    if column.kind == 'text':
        return str(raw).strip(), None, None
    if column.kind == 'number':
        try:
            return Decimal(str(raw).replace(',', '').strip()), None, None
        except InvalidOperation:
            return None, f'"{raw}" is not a number.', f'Enter {column.header} as a plain number such as 12.50, with no currency symbol or letters.'
    if column.kind == 'date':
        if isinstance(raw, datetime):
            return raw.date(), None, None
        if isinstance(raw, date):
            return raw, None, None
        text = str(raw).strip()
        formats = ['%Y-%m-%d'] + (['%m/%d/%Y', '%m/%d/%y'] if date_format == 'MM/DD/YYYY' else ['%d/%m/%Y', '%d/%m/%y'])
        for pattern in formats:
            try:
                return datetime.strptime(text, pattern).date(), None, None
            except ValueError:
                continue
        return None, f'"{raw}" is not a date.', f'Enter {column.header} as a date such as 2026-01-31, or format the cell as a date in Excel.'
    if column.kind == 'yesno':
        text = str(raw).strip().lower()
        if text in YES:
            return True, None, None
        if text in NO:
            return False, None, None
        return None, f'"{raw}" is not Yes or No.', f'Write Yes or No in {column.header}.'
    if column.kind == 'choice':
        text = str(raw).strip().lower().replace(' ', '_')
        for option in column.choices:
            if text == option.lower().replace(' ', '_'):
                return option.lower().replace(' ', '_'), None, None
        return None, f'"{raw}" is not one of the allowed values.', f'Use one of: {", ".join(column.choices)}.'
    return str(raw).strip(), None, None


def _explain(spec, errors):
    """Turns serializer errors into (problem, how to fix) pairs in the words of the template."""
    headers = {c.key: c.header for c in spec.columns}
    out = []
    for key, messages in errors.items():
        message = str(messages[0] if isinstance(messages, (list, tuple)) else messages)
        header = headers.get(key, key.replace('_', ' ').capitalize())
        lowered = message.lower()
        if 'already exists' in lowered or 'already linked' in lowered:
            fix = f'This {header} is already in the system. Change it, or remove the row if the record already exists.'
        elif 'required' in lowered or 'blank' in lowered:
            fix = f'Fill in {header} for this row.'
        elif 'valid' in lowered or 'number' in lowered or 'decimal' in lowered:
            fix = f'Check the format of {header} against the template.'
        elif 'not found' in lowered:
            fix = f'Check the spelling of {header}. It must match an existing record.'
        elif 'ensure' in lowered:
            fix = f'Shorten or correct {header}.'
        else:
            fix = f'Correct {header} and upload the file again.'
        out.append((f'{header}: {message}' if key in headers else message, fix))
    return out


# ---------------------------------------------------------------------------
# Check and import
# ---------------------------------------------------------------------------
def _validate_rows(spec, organization, request, rows):
    from Organization.models import OrganizationSettings
    date_format = OrganizationSettings.objects.filter(organization=organization).values_list('date_format', flat=True).first() or 'YYYY-MM-DD'
    columns = {c.key: c for c in spec.columns}
    seen = {key: {} for key in spec.unique}
    results = []
    for number, cells in rows:
        problems, values = [], {}
        for key, column in columns.items():
            if key not in cells:
                continue
            value, problem, fix = _convert(column, cells[key], date_format)
            if problem:
                problems.append((column.header, problem, fix))
            elif value is None and column.required:
                problems.append((column.header, f'{column.header} is empty.', f'Fill in {column.header} for this row.'))
            if value is not None:
                values[key] = value
        for key in spec.unique:
            value = values.get(key)
            if value is None:
                continue
            marker = str(value).strip().lower()
            if marker in seen[key]:
                problems.append((columns[key].header, f'{columns[key].header} "{value}" is already on row {seen[key][marker]} of this file.',
                                 'Each row needs its own value here. Change it or delete the repeated row.'))
            else:
                seen[key][marker] = number
        data = {}
        if not problems:
            data, extra = spec.prepare(organization, request, values) if spec.prepare else (values, [])
            problems.extend(extra)
        if not problems:
            serializer = spec.serializer()(data=_serializer_input(data), context={'organization': organization, 'request': request})
            if not serializer.is_valid():
                for problem, fix in _explain(spec, serializer.errors):
                    problems.append((None, problem, fix))
        name = str(values.get(spec.name_key) or cells.get(spec.name_key) or '')[:120]
        if spec.key == 'employees' and values.get('last_name'):
            name = f'{name} {values["last_name"]}'.strip()
        results.append({'row': number, 'name': name, 'status': 'skipped' if problems else 'ready',
                        'problem': ' '.join(p[1] for p in problems), 'fix': ' '.join(p[2] for p in problems),
                        'data': None if problems else _json_safe(data)})
    return results


def _serializer_input(data):
    data = dict(data)
    data.pop('category_new', None)
    return data


def _json_safe(data):
    return {k: (str(v) if isinstance(v, (Decimal, date)) else v.pk if hasattr(v, 'pk') else v) for k, v in data.items()}


def check_file(organization, request, spec, upload):
    if upload is None:
        raise ServiceError('Choose an Excel file to check.')
    if not upload.name.lower().endswith('.xlsx'):
        raise ServiceError('Upload an Excel file ending in .xlsx. Use "Save as" in Excel if you have an older .xls or a CSV file.')
    if upload.size > MAX_BYTES:
        raise ServiceError('The file is larger than 5 MB.')
    content = upload.read()
    rows = _read_rows(spec, content)
    results = _validate_rows(spec, organization, request, rows)
    ready = sum(1 for r in results if r['status'] == 'ready')
    job = ImportJob(organization=organization, kind=spec.key, original_name=upload.name[:255], total_rows=len(results), ready_rows=ready,
                    results=results, created_by=request.user)
    job.file.save(upload.name, ContentFile(content), save=False)
    job.save()
    return job


def run_import(job, request):
    spec = get_spec(job.kind, request.user)
    if job.status != ImportJob.CHECKED:
        raise ServiceError('This file has already been imported. Upload it again to import more.')
    if job.created_by_id != request.user.pk:
        raise ServiceError('Only the person who checked the file can import it.', 403)
    organization = job.organization
    done = 0
    results = job.results
    for result in results:
        if result['status'] != 'ready':
            continue
        try:
            with transaction.atomic():
                data = _prepare_for_save(spec, organization, request, result['data'])
                serializer = spec.serializer()(data=data, context={'organization': organization, 'request': request})
                if not serializer.is_valid():
                    raise ServiceError('; '.join(p for p, _ in _explain(spec, serializer.errors)))
                serializer.save(organization=organization)
            result['status'] = 'imported'
            done += 1
        except ServiceError as error:
            result.update(status='failed', problem=str(error), fix='Fix this row and upload the file again.')
        except Exception:
            result.update(status='failed', problem='This row could not be saved.', fix='Check the values in this row and upload the file again.')
        result['data'] = None
    job.status, job.imported_rows, job.results = ImportJob.IMPORTED, done, results
    job.save()
    return job


def _prepare_for_save(spec, organization, request, data):
    """Creates what a row refers to (a new category) and turns saved data back into serializer input."""
    data = dict(data)
    new_category = data.pop('category_new', None)
    if new_category:
        from Inventory.models import Category
        category, _ = Category.objects.get_or_create(organization=organization, name=new_category)
        data['category'] = category.pk
    return data


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def build_report(job):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Import report'
    sheet.append(['Row', 'Name', 'Result', 'Problem', 'How to fix'])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = HEADER_FILL
    bad = PatternFill('solid', fgColor='FDECEA')
    for result in job.results:
        sheet.append([result['row'], result['name'], result['status'].capitalize(), result['problem'], result['fix']])
        if result['status'] in ('skipped', 'failed'):
            for cell in sheet[sheet.max_row]:
                cell.fill = bad
    for letter, width in zip('ABCDE', (7, 34, 12, 60, 60)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = 'A2'
    out = BytesIO()
    workbook.save(out)
    return out.getvalue()


def build_export(title, columns, rows):
    """A workbook of rows the browser already holds. A cell that would run as a formula is stored as text."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = re.sub(r'[\[\]\*\?/\\:]', ' ', title or 'Export')[:31] or 'Export'
    sheet.append([_safe(c) for c in columns])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = HEADER_FILL
    for row in rows:
        sheet.append([_safe(v) for v in row])
    for index, column in enumerate(columns, 1):
        width = max([len(str(column))] + [len(str(r[index - 1])) for r in rows[:200] if index - 1 < len(r)])
        sheet.column_dimensions[get_column_letter(index)].width = min(max(width + 2, 10), 60)
    sheet.freeze_panes = 'A2'
    out = BytesIO()
    workbook.save(out)
    return out.getvalue()


def _safe(value):
    if value is None:
        return ''
    text = str(value)
    if re.match(r'^-?\d+(\.\d+)?$', text):
        return float(text) if '.' in text else int(text)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text
