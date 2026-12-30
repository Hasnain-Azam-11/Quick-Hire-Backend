from rest_framework import serializers

from .models import Payment, Payout, WorkerDue


class PaymentDetailSerializer(serializers.ModelSerializer):
    """Contact-masked representation of a Payment (NO phone numbers, CNIC, or email)."""

    category_name = serializers.CharField(
        source='service_request.category.name',
        read_only=True,
    )
    tier = serializers.CharField(
        source='service_request.tier',
        read_only=True,
    )
    client_name = serializers.SerializerMethodField()
    worker_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            'id',
            'service_request',
            'category_name',
            'tier',
            'client_name',
            'worker_name',
            'amount',
            'commission_rate',
            'commission_amount',
            'worker_earning',
            'method',
            'status',
            'worker_cash_confirmed',
            'client_cash_confirmed',
            'transaction_ref',
            'paid_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_client_name(self, obj):
        user = obj.service_request.client.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username

    def get_worker_name(self, obj):
        worker = obj.service_request.assigned_worker
        if not worker:
            return None
        user = worker.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class PayOnlineSerializer(serializers.Serializer):
    """Validates optional payment gateway reference for POST /finance/payments/<id>/pay-online/."""

    transaction_ref = serializers.CharField(
        max_length=120,
        required=False,
        allow_blank=True,
        default='',
    )

    def validate_transaction_ref(self, value):
        return value.strip()


class WorkerDueSerializer(serializers.ModelSerializer):
    """Read-only representation of a WorkerDue record."""

    service_request = serializers.IntegerField(
        source='payment.service_request_id',
        read_only=True,
    )

    class Meta:
        model = WorkerDue
        fields = [
            'id',
            'payment',
            'service_request',
            'amount_due',
            'due_type',
            'status',
            'settled_at',
            'created_at',
        ]
        read_only_fields = fields


class PayoutSerializer(serializers.ModelSerializer):
    """Read-only representation of a Payout record."""

    class Meta:
        model = Payout
        fields = [
            'id',
            'payout_type',
            'amount',
            'period_month',
            'status',
            'paid_at',
            'created_at',
        ]
        read_only_fields = fields
