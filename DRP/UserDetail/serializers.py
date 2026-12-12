from django.conf import settings
from rest_framework import serializers

from AccessControl.models import Membership

from .models import User


class UserSerializer(serializers.ModelSerializer):
    """Explicit fields only: passwords and platform flags are never exposed."""

    class Meta:
        model = User
        fields = ('id', 'email', 'first_name', 'last_name', 'contact_number', 'theme', 'template',
                  'is_active', 'last_login')


class MemberSerializer(serializers.ModelSerializer):
    """A user as seen inside an organization (user details plus membership)."""

    user = UserSerializer(read_only=True)
    department_name = serializers.CharField(source='department.name', read_only=True, default=None)
    reports_to_name = serializers.SerializerMethodField()
    branches = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ('id', 'user', 'employee_code', 'designation', 'department', 'department_name',
                  'reports_to', 'reports_to_name', 'all_branches', 'branches', 'roles', 'active', 'created_at')

    def get_reports_to_name(self, obj):
        return obj.reports_to.user.get_full_name() or obj.reports_to.user.email if obj.reports_to_id else None

    def get_branches(self, obj):
        return [{'id': b.pk, 'name': b.name} for b in obj.branches.all()]

    def get_roles(self, obj):
        return [{'id': r.pk, 'name': r.name} for r in obj.roles.all()]


class MemberWriteSerializer(serializers.Serializer):
    """Validates input shape only. Whether the referenced department, branches and roles
    belong to the organization is checked in UserDetail.services."""

    email = serializers.EmailField(required=False)
    password = serializers.CharField(required=False, write_only=True, trim_whitespace=False, max_length=128)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    contact_number = serializers.CharField(required=False, allow_blank=True, max_length=20)
    employee_code = serializers.CharField(required=False, allow_blank=True, max_length=30)
    designation = serializers.CharField(required=False, allow_blank=True, max_length=100)
    department_id = serializers.IntegerField(required=False, allow_null=True)
    reports_to_id = serializers.IntegerField(required=False, allow_null=True)
    branch_ids = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=200)
    all_branches = serializers.BooleanField(required=False)
    role_ids = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=50)
    active = serializers.BooleanField(required=False)  # update only; needs core.user.deactivate


class PreferencesSerializer(serializers.Serializer):
    """What a user may change about themselves."""

    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    contact_number = serializers.CharField(required=False, allow_blank=True, max_length=20)
    theme = serializers.ChoiceField(choices=['light', 'dark'], required=False, allow_blank=True)
    template = serializers.CharField(required=False, allow_blank=True, max_length=30)

    def validate_template(self, value):
        if value and value not in [item['key'] for item in settings.DRP_TEMPLATES]:
            raise serializers.ValidationError('Unknown template.')
        return value
