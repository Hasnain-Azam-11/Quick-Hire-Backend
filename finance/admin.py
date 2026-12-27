from django.contrib import admin
from .models import Payment, Payout, WorkerDue


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'service_request', 'amount', 'method', 'status',
        'commission_amount', 'worker_earning', 'worker_cash_confirmed', 'client_cash_confirmed',
    ]
    list_filter = ['method', 'status', 'worker_cash_confirmed', 'client_cash_confirmed']
    search_fields = ['transaction_ref', 'service_request__id']


@admin.register(WorkerDue)
class WorkerDueAdmin(admin.ModelAdmin):
    list_display = ['id', 'worker', 'payment', 'due_type', 'amount_due', 'status', 'settled_by', 'settled_at']
    list_filter = ['due_type', 'status']
    search_fields = ['worker__client_profile__user__username']


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ['id', 'worker', 'payout_type', 'amount', 'period_month', 'status', 'processed_by', 'paid_at']
    list_filter = ['payout_type', 'status', 'period_month']
    search_fields = ['worker__client_profile__user__username']
