from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from utils.models import TenantModel, TimeStampedModel
from utils.validators import (
    validate_currency_code, validate_hex_color, validate_org_slug, validate_timezone_name,
)


class Organization(TimeStampedModel):
    """A customer. Never deleted, only deactivated, so its data is always recoverable."""

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=40, unique=True, validators=[validate_org_slug],
                            help_text='Subdomain in SaaS mode, for example "acme" for acme.yourdomain.com.')
    legal_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    contact_number = models.CharField(max_length=20, blank=True)
    user_limit = models.PositiveIntegerField(default=1000)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class OrganizationSettings(TimeStampedModel):
    """Organization-wide settings: branding, localization and company details."""

    DATE_FORMAT_CHOICES = [('DD/MM/YYYY', 'DD/MM/YYYY'), ('MM/DD/YYYY', 'MM/DD/YYYY'), ('YYYY-MM-DD', 'YYYY-MM-DD')]
    NUMBER_FORMAT_CHOICES = [
        ('international', '1,234,567.89'),
        ('european', '1.234.567,89'),
        ('indian', '12,34,567.89'),
    ]

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='settings')

    # Branding. Template keys are validated against settings.DRP_TEMPLATES.
    logo = models.ImageField(upload_to='org_logos/', blank=True)
    brand_primary = models.CharField(max_length=7, default='#0E6B6B', validators=[validate_hex_color])
    brand_accent = models.CharField(max_length=7, default='#F2A93B', validators=[validate_hex_color])
    template = models.CharField(max_length=30, default='modern')
    default_theme = models.CharField(max_length=10, choices=[('light', 'Light'), ('dark', 'Dark')], default='light')

    # Printed documents: which layout, whether the logo is shown (otherwise the company name), and a closing note.
    print_layout = models.CharField(max_length=30, default='modern')
    print_show_logo = models.BooleanField(default=True)
    print_footer = models.CharField(max_length=500, blank=True, help_text='Bank details, terms or a thank-you line.')

    # Localization. Nothing here assumes a country: the defaults are neutral.
    currency = models.CharField(max_length=3, default='USD', validators=[validate_currency_code])
    timezone = models.CharField(max_length=64, default='UTC', validators=[validate_timezone_name])
    date_format = models.CharField(max_length=12, choices=DATE_FORMAT_CHOICES, default='YYYY-MM-DD')
    number_format = models.CharField(max_length=15, choices=NUMBER_FORMAT_CHOICES, default='international')
    fiscal_year_start_month = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(12)])

    # Company details (printed on documents)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    tax_id = models.CharField(max_length=50, blank=True)
    website = models.URLField(blank=True)

    class Meta:
        verbose_name_plural = 'Organization settings'

    def __str__(self):
        return f'{self.organization} settings'


class ModuleSetting(TenantModel):
    """Per-module settings (for example whether leave needs the manager's approval).
    Each module defines and validates its own keys."""

    module_key = models.CharField(max_length=50)
    key = models.CharField(max_length=100)
    value = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'module_key', 'key'], name='uniq_module_setting'),
        ]

    def __str__(self):
        return f'{self.organization} / {self.module_key}.{self.key}'


class DocumentSequence(TenantModel):
    """Last number issued for a type of document in a year, and for a branch that has its own numbering
    (see Organization.numbering). year is 0 for numbers that never restart."""

    doc_type = models.CharField(max_length=50)
    year = models.PositiveSmallIntegerField()
    branch = models.ForeignKey('Branch', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'doc_type', 'year'], condition=models.Q(branch__isnull=True),
                                    name='uniq_document_sequence'),
            models.UniqueConstraint(fields=['organization', 'doc_type', 'year', 'branch'], condition=models.Q(branch__isnull=False),
                                    name='uniq_document_sequence_branch'),
        ]

    def __str__(self):
        return f'{self.organization} / {self.doc_type} / {self.year}: {self.last_number}'


class NumberingRule(TenantModel):
    """How the numbers of one kind of document look. Without a row the built-in format is used.
    A rule with a branch applies to documents made by people who work in that branch only."""

    doc_type = models.CharField(max_length=50)
    branch = models.ForeignKey('Branch', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    prefix = models.CharField(max_length=12, blank=True)
    suffix = models.CharField(max_length=12, blank=True)
    separator = models.CharField(max_length=2, blank=True, default='-')
    include_year = models.BooleanField(default=True)
    restart_yearly = models.BooleanField(default=True, help_text='Start again at 1 every year. Needs the year in the number.')
    width = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(10)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'doc_type'], condition=models.Q(branch__isnull=True), name='uniq_numbering_rule'),
            models.UniqueConstraint(fields=['organization', 'doc_type', 'branch'], condition=models.Q(branch__isnull=False),
                                    name='uniq_numbering_rule_branch'),
        ]

    def __str__(self):
        return f'{self.organization} / {self.doc_type}'


class TaxRate(TenantModel):
    """A named tax rate (for example "VAT 20%") that purchase and sales document lines pick from.
    Documents keep a copy of the percentage, so changing a rate never alters past documents."""

    name = models.CharField(max_length=100)
    rate = models.DecimalField(max_digits=5, decimal_places=2, help_text='Percentage, for example 18 for 18%.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'name'], name='uniq_tax_rate_name_per_org'),
        ]

    def __str__(self):
        return f'{self.name} ({self.rate}%)'


class Branch(TenantModel):
    """A branch, factory or location of an organization."""

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    is_head_office = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Branches'
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_branch_code_per_org'),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class Department(TenantModel):
    """A department. Leave `branch` empty for an organization-wide department."""

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20)
    branch = models.ForeignKey('Branch', null=True, blank=True, on_delete=models.PROTECT, related_name='departments')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_department_code_per_org'),
        ]

    def clean(self):
        if self.branch_id and self.branch.organization_id != self.organization_id:
            raise ValidationError({'branch': 'The branch must belong to the same organization.'})

    def __str__(self):
        return self.name


class Module(models.Model):
    """Catalog of modules available on the platform (synced from Organization.registry)."""

    key = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=30, default='box')
    sort_order = models.PositiveIntegerField(default=100)
    is_core = models.BooleanField(default=False)
    active = models.BooleanField(default=True, help_text='Untick to stop offering this module to customers.')
    requires = models.ManyToManyField('self', symmetrical=False, blank=True, related_name='required_by')
    enhanced_by = models.ManyToManyField('self', symmetrical=False, blank=True, related_name='enhances')

    class Meta:
        ordering = ['sort_order', 'key']

    def __str__(self):
        return self.name


class OrganizationModule(TimeStampedModel):
    """Which modules an organization has. Disabling keeps all data; enabling again restores access."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='module_links')
    module = models.ForeignKey(Module, on_delete=models.PROTECT, related_name='organization_links')
    enabled = models.BooleanField(default=True)
    enabled_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'module'], name='uniq_org_module'),
        ]

    def clean(self):
        if self.enabled and self.module_id and self.organization_id:
            enabled_keys = set(
                OrganizationModule.objects.filter(organization_id=self.organization_id, enabled=True)
                .exclude(pk=self.pk).values_list('module__key', flat=True)
            )
            missing = [m.name for m in self.module.requires.exclude(is_core=True).exclude(key__in=enabled_keys)]
            if missing:
                raise ValidationError(f'{self.module.name} requires: {", ".join(missing)}.')

    def __str__(self):
        return f'{self.organization} / {self.module} ({"on" if self.enabled else "off"})'


class Subscription(TimeStampedModel):
    """Customer plan and validity. Expiry never deletes data; it only changes access.

    Access policy:
      trial / active  -> full access
      expired         -> read-only (data can be viewed and exported, nothing changes)
      suspended       -> blocked
    """

    TRIAL, ACTIVE, EXPIRED, SUSPENDED = 'trial', 'active', 'expired', 'suspended'
    STATUS_CHOICES = [(TRIAL, 'Trial'), (ACTIVE, 'Active'), (EXPIRED, 'Expired'), (SUSPENDED, 'Suspended')]

    ACCESS_BY_STATUS = {TRIAL: 'full', ACTIVE: 'full', EXPIRED: 'read_only', SUSPENDED: 'blocked'}

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='subscription')
    plan_name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=ACTIVE)
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True, help_text='Leave empty for no expiry.')
    trial_ends_on = models.DateField(null=True, blank=True)
    renewed_at = models.DateTimeField(null=True, blank=True)

    @property
    def effective_status(self):
        today = timezone.localdate()
        if self.status == self.SUSPENDED:
            return self.SUSPENDED
        if self.status == self.TRIAL and self.trial_ends_on and self.trial_ends_on < today:
            return self.EXPIRED
        if self.status == self.ACTIVE and self.end_date and self.end_date < today:
            return self.EXPIRED
        return self.status

    @property
    def access_level(self):
        return self.ACCESS_BY_STATUS[self.effective_status]

    def __str__(self):
        return f'{self.organization} / {self.effective_status}'
