from django.utils import timezone
from rest_framework import serializers

from .models import Account, Bill, BillLine, BillPayment, Journal, JournalLine


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
class AccountSerializer(serializers.ModelSerializer):
    type_label = serializers.CharField(source='get_account_type_display', read_only=True)
    balance = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ('id', 'code', 'name', 'account_type', 'type_label', 'description', 'is_system', 'active', 'balance')
        read_only_fields = ('id', 'is_system')

    def get_balance(self, obj):
        debits = getattr(obj, 'debits', None)
        if debits is None:
            return None
        credits = obj.credits or 0
        return (debits or 0) - credits if obj.debit_normal else credits - (debits or 0)

    def validate_code(self, value):
        value = value.strip().upper()
        clash = Account.objects.filter(organization=self.context['organization'], code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
            if self.instance.is_system and value != self.instance.code:
                raise serializers.ValidationError('The code of a standard account cannot change.')
        if clash.exists():
            raise serializers.ValidationError('An account with this code already exists.')
        return value

    def validate_account_type(self, value):
        if self.instance and value != self.instance.account_type and (self.instance.is_system or self.instance.journal_lines.exists()):
            raise serializers.ValidationError('The type of an account that is standard or has entries cannot change.')
        return value

    def validate_active(self, value):
        if not value and self.instance and self.instance.is_system:
            raise serializers.ValidationError('Standard accounts cannot be switched off.')
        return value


# ---------------------------------------------------------------------------
# Journal entries
# ---------------------------------------------------------------------------
def _person(user):
    return (user.get_full_name() or user.email) if user else None


class JournalLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)
    account_name = serializers.CharField(source='account.name', read_only=True)

    class Meta:
        model = JournalLine
        fields = ('id', 'account', 'account_code', 'account_name', 'debit', 'credit', 'memo')


class JournalListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    is_automatic = serializers.SerializerMethodField()

    class Meta:
        model = Journal
        fields = ('id', 'number', 'status', 'status_label', 'journal_date', 'memo', 'source_type', 'source_id', 'total',
                  'is_automatic', 'created_by_name')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)

    def get_is_automatic(self, obj):
        return bool(obj.source_type)


class JournalSerializer(JournalListSerializer):
    lines = JournalLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    reversal_of_number = serializers.CharField(source='reversal_of.number', read_only=True, default='')
    reversed_by = serializers.SerializerMethodField()

    class Meta(JournalListSerializer.Meta):
        fields = JournalListSerializer.Meta.fields + ('notes', 'posted_by_name', 'posted_at', 'reversal_of',
                                                      'reversal_of_number', 'reversed_by', 'lines')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)

    def get_reversed_by(self, obj):
        reversal = obj.reversals.first()
        return {'id': reversal.pk, 'number': reversal.number} if reversal else None


class JournalLineInput(serializers.Serializer):
    account_id = serializers.IntegerField()
    debit = serializers.DecimalField(max_digits=16, decimal_places=2, required=False, min_value=0)
    credit = serializers.DecimalField(max_digits=16, decimal_places=2, required=False, min_value=0)
    memo = serializers.CharField(required=False, allow_blank=True, max_length=255)


class JournalInput(serializers.Serializer):
    journal_date = serializers.DateField(required=False)
    memo = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = JournalLineInput(many=True, required=False, max_length=200)


# ---------------------------------------------------------------------------
# Bills
# ---------------------------------------------------------------------------
class BillLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)
    account_name = serializers.CharField(source='account.name', read_only=True)

    class Meta:
        model = BillLine
        fields = ('id', 'description', 'account', 'account_code', 'account_name', 'amount', 'tax_amount')


class BillPaymentSerializer(serializers.ModelSerializer):
    paid_from_name = serializers.CharField(source='paid_from.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = BillPayment
        fields = ('id', 'payment_date', 'amount', 'paid_from', 'paid_from_name', 'reference', 'created_by_name')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class BillListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    is_overdue = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Bill
        fields = ('id', 'number', 'status', 'status_label', 'supplier', 'reference', 'bill_date', 'due_date', 'subtotal',
                  'tax_total', 'total', 'paid_amount', 'balance', 'is_overdue', 'created_by_name')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)

    def get_is_overdue(self, obj):
        return bool(obj.status in Bill.OPEN and obj.due_date and obj.due_date < timezone.localdate())


class BillSerializer(BillListSerializer):
    lines = BillLineSerializer(many=True, read_only=True)
    payments = BillPaymentSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()

    class Meta(BillListSerializer.Meta):
        fields = BillListSerializer.Meta.fields + ('notes', 'posted_by_name', 'posted_at', 'lines', 'payments')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)


class BillLineInput(serializers.Serializer):
    description = serializers.CharField(max_length=255)
    account_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0)
    tax_amount = serializers.DecimalField(max_digits=16, decimal_places=2, required=False, min_value=0)


class BillInput(serializers.Serializer):
    supplier = serializers.CharField(required=False, max_length=200)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    bill_date = serializers.DateField(required=False)
    due_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = BillLineInput(many=True, required=False, max_length=200)


class BillPaymentInput(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0)
    paid_from_id = serializers.IntegerField()
    payment_date = serializers.DateField(required=False)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
