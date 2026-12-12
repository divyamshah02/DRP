from django.conf import settings
from rest_framework import serializers

from .models import Branch, Department, Organization, OrganizationSettings, TaxRate

MAX_LOGO_BYTES = 2 * 1024 * 1024
ALLOWED_LOGO_TYPES = ('image/png', 'image/jpeg', 'image/webp')

BRANDING_FIELDS = {'logo', 'remove_logo', 'brand_primary', 'brand_accent', 'template', 'default_theme'}


class OrganizationInfoSerializer(serializers.ModelSerializer):
    """Basic company details. The slug, user limit and active flag are platform-controlled."""

    class Meta:
        model = Organization
        fields = ('id', 'name', 'slug', 'legal_name', 'email', 'contact_number', 'user_limit')
        read_only_fields = ('id', 'slug', 'user_limit')


class OrganizationSettingsSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()
    currency = serializers.RegexField(r'^[A-Za-z]{3}$', required=False,
                                      error_messages={'invalid': 'Enter a 3-letter currency code such as USD.'})

    class Meta:
        model = OrganizationSettings
        fields = (
            'logo', 'logo_url', 'brand_primary', 'brand_accent', 'template', 'default_theme',
            'currency', 'timezone', 'date_format', 'number_format', 'fiscal_year_start_month',
            'address', 'city', 'state', 'country', 'postal_code', 'tax_id', 'website',
            'print_layout', 'print_show_logo', 'print_footer',
        )
        extra_kwargs = {'logo': {'write_only': True, 'required': False}}

    def get_logo_url(self, obj):
        return obj.logo.url if obj.logo else ''

    def validate_template(self, value):
        if value not in [item['key'] for item in settings.DRP_TEMPLATES]:
            raise serializers.ValidationError('Unknown template.')
        return value

    def validate_print_layout(self, value):
        if value not in [item['key'] for item in settings.DRP_TEMPLATES]:
            raise serializers.ValidationError('Unknown layout.')
        return value

    def validate_currency(self, value):
        return value.upper()

    def validate_logo(self, value):
        if value.size > MAX_LOGO_BYTES:
            raise serializers.ValidationError('The logo must be 2 MB or smaller.')
        if getattr(value, 'content_type', None) not in ALLOWED_LOGO_TYPES:
            raise serializers.ValidationError('The logo must be a PNG, JPEG or WebP image.')
        return value


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ('id', 'name', 'code', 'address', 'city', 'state', 'country', 'postal_code',
                  'is_head_office', 'active')
        read_only_fields = ('id',)

    def validate_code(self, value):
        organization = self.context['organization']
        clash = Branch.objects.filter(organization=organization, code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('This branch code is already in use.')
        return value.upper()


class DepartmentSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)

    class Meta:
        model = Department
        fields = ('id', 'name', 'code', 'branch', 'branch_name', 'active')
        read_only_fields = ('id',)

    def validate_code(self, value):
        organization = self.context['organization']
        clash = Department.objects.filter(organization=organization, code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('This department code is already in use.')
        return value.upper()

    def validate_branch(self, value):
        if value is not None and value.organization_id != self.context['organization'].pk:
            raise serializers.ValidationError('Branch not found.')
        return value


class TaxRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxRate
        fields = ('id', 'name', 'rate', 'active')
        read_only_fields = ('id',)

    def validate_name(self, value):
        clash = TaxRate.objects.filter(organization=self.context['organization'], name__iexact=value.strip())
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('A tax rate with this name already exists.')
        return value.strip()

    def validate_rate(self, value):
        if value < 0 or value > 100:
            raise serializers.ValidationError('The rate must be between 0 and 100.')
        return value
