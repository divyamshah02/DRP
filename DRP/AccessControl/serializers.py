from rest_framework import serializers

from .constants import SCOPE_CHOICES
from .models import Permission, Role


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ('code', 'module_key', 'label', 'group', 'scopable')


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ('id', 'name', 'description', 'is_system', 'active', 'permissions', 'member_count')

    def get_permissions(self, obj):
        return [{'code': rp.permission.code, 'scope': rp.scope} for rp in obj.role_permissions.all()]

    def get_member_count(self, obj):
        return obj.members.filter(active=True).count()


class RolePermissionInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=100)
    scope = serializers.ChoiceField(choices=[key for key, _ in SCOPE_CHOICES], required=False)


class RoleWriteSerializer(serializers.Serializer):
    name = serializers.CharField(required=False, max_length=100)
    description = serializers.CharField(required=False, allow_blank=True, max_length=255)
    active = serializers.BooleanField(required=False)
    permissions = RolePermissionInputSerializer(many=True, required=False)
