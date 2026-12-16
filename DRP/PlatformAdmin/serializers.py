from rest_framework import serializers

from Organization.models import Subscription


class CustomerCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    slug = serializers.CharField(max_length=40)
    email = serializers.EmailField(required=False, allow_blank=True, default='')
    contact_number = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    user_limit = serializers.IntegerField(min_value=1, max_value=100000, required=False, default=1000)
    admin_email = serializers.EmailField()
    admin_first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    admin_password = serializers.CharField(max_length=128, trim_whitespace=False)
    plan_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    status = serializers.ChoiceField(choices=[Subscription.TRIAL, Subscription.ACTIVE], required=False,
                                     default=Subscription.ACTIVE)
    end_date = serializers.DateField(required=False, allow_null=True, default=None)
    trial_ends_on = serializers.DateField(required=False, allow_null=True, default=None)
    module_keys = serializers.ListField(child=serializers.SlugField(), required=False, default=list)


class OrganizationUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    legal_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    contact_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    user_limit = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    active = serializers.BooleanField(required=False)


class SubscriptionUpdateSerializer(serializers.Serializer):
    plan_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=[c[0] for c in Subscription.STATUS_CHOICES], required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False, allow_null=True)
    trial_ends_on = serializers.DateField(required=False, allow_null=True)


class ModuleToggleSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class AdministratorSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class PasswordSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class ActiveSerializer(serializers.Serializer):
    active = serializers.BooleanField()


class PriceItemInputSerializer(serializers.Serializer):
    key = serializers.SlugField(max_length=50)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


class PriceBundleInputSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False, allow_null=True, default=None)
    name = serializers.CharField(max_length=100)
    tag = serializers.CharField(max_length=30, required=False, allow_blank=True, default='')
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    includes = serializers.ListField(child=serializers.SlugField(max_length=50), min_length=1, max_length=20)
    highlight = serializers.BooleanField(required=False, default=False)


class PricingSettingsInputSerializer(serializers.Serializer):
    gst_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    amc_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    amc_minimum = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    amc_included_months = serializers.IntegerField(min_value=0, max_value=60)
    shared_hosting_monthly = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    private_hosting_monthly = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    trial_days = serializers.IntegerField(min_value=0, max_value=365)
    currency_symbol = serializers.CharField(max_length=5)


class PricingSaveSerializer(serializers.Serializer):
    settings = PricingSettingsInputSerializer()
    items = serializers.ListField(child=PriceItemInputSerializer(), min_length=1, max_length=30)
    bundles = serializers.ListField(child=PriceBundleInputSerializer(), max_length=20)
