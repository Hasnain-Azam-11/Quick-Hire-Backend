"""Business logic services for the finance app (Online Payments, Cash Proof, Disputes)."""
from datetime import timedelta
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Payment, Payout, WorkerDue


@transaction.atomic
def pay_online(*, payment, transaction_ref=''):
    """
    Marks an 'online' pending Payment as 'paid'.
    Mock online payment only — must be replaced by a verified payment gateway
    callback before production use. Always generates transaction_ref server-side.
    If the assigned worker is a Freelancer with positive worker_earning,
    creates a pending 85% 'freelancer_payout' record for Finance Admin settlement.
    """
    # Mock online payment only — must be replaced by a verified gateway callback.
    if not settings.DEBUG:
        raise ValidationError({
            'detail': "Mock online payment is disabled when DEBUG is False."
        })

    locked_payment = (
        Payment.objects.select_for_update()
        .get(pk=payment.pk)
    )

    if locked_payment.method != 'online':
        raise ValidationError({
            'detail': "This payment uses cash on completion and cannot be paid online."
        })

    if locked_payment.status != 'pending':
        raise ValidationError({
            'detail': f"Cannot pay online when payment status is '{locked_payment.status}'."
        })

    # Always ignore client-supplied transaction_ref and generate it server-side.
    ref = f"QH-{locked_payment.id}-{uuid.uuid4().hex[:10].upper()}"

    locked_payment.status = 'paid'
    locked_payment.transaction_ref = ref
    locked_payment.paid_at = timezone.now()
    locked_payment.save(update_fields=['status', 'transaction_ref', 'paid_at', 'updated_at'])

    worker = locked_payment.service_request.assigned_worker
    if (
        worker is not None
        and worker.worker_type == 'freelancer'
        and locked_payment.worker_earning > Decimal('0.00')
    ):
        Payout.objects.create(
            worker=worker,
            payout_type='freelancer_payout',
            amount=locked_payment.worker_earning,
            status='pending',
        )

    return locked_payment


def _finalize_cash_payment_if_both_confirmed(locked_payment):
    """
    Flips a cash payment to 'paid' once both worker and client have confirmed,
    and auto-creates the 1:1 WorkerDue record:
      - Team Member -> 100% of payment.amount ('team_full_cash')
      - Freelancer  -> 15% commission_amount ('freelancer_commission')
    """
    if not (locked_payment.worker_cash_confirmed and locked_payment.client_cash_confirmed):
        return

    locked_payment.status = 'paid'
    locked_payment.paid_at = timezone.now()
    locked_payment.save(update_fields=['status', 'paid_at', 'updated_at'])

    worker = locked_payment.service_request.assigned_worker
    if worker is None:
        return

    if locked_payment.commission_rate == Decimal('0.00'):
        due_type = 'team_full_cash'
        amount_due = locked_payment.amount
    else:
        due_type = 'freelancer_commission'
        amount_due = locked_payment.commission_amount

    if amount_due > Decimal('0.00'):
        WorkerDue.objects.get_or_create(
            payment=locked_payment,
            defaults={
                'worker': worker,
                'amount_due': amount_due,
                'due_type': due_type,
                'status': 'unpaid',
            },
        )


@transaction.atomic
def worker_confirm_cash(*, payment):
    """Worker marks cash as collected on a pending cash Payment."""
    locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if locked_payment.method != 'cash':
        raise ValidationError({'detail': "Only cash payments support cash confirmation."})

    if locked_payment.status != 'pending':
        raise ValidationError({
            'detail': f"Cannot confirm cash when payment status is '{locked_payment.status}'."
        })

    if locked_payment.worker_cash_confirmed:
        raise ValidationError({'detail': "Worker has already confirmed cash collection."})

    locked_payment.worker_cash_confirmed = True
    locked_payment.save(update_fields=['worker_cash_confirmed', 'updated_at'])

    _finalize_cash_payment_if_both_confirmed(locked_payment)
    return locked_payment


@transaction.atomic
def client_confirm_cash(*, payment):
    """Client marks cash as paid on a pending cash Payment."""
    locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if locked_payment.method != 'cash':
        raise ValidationError({'detail': "Only cash payments support cash confirmation."})

    if locked_payment.status != 'pending':
        raise ValidationError({
            'detail': f"Cannot confirm cash when payment status is '{locked_payment.status}'."
        })

    if locked_payment.client_cash_confirmed:
        raise ValidationError({'detail': "Client has already confirmed cash payment."})

    locked_payment.client_cash_confirmed = True
    locked_payment.save(update_fields=['client_cash_confirmed', 'updated_at'])

    _finalize_cash_payment_if_both_confirmed(locked_payment)
    return locked_payment


@transaction.atomic
def dispute_payment(*, payment):
    """Escalates a pending cash Payment to 'disputed' for Finance Admin investigation."""
    locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if locked_payment.method != 'cash':
        raise ValidationError({'detail': "Disputes are only supported for cash payments."})

    if locked_payment.status != 'pending':
        raise ValidationError({
            'detail': f"Cannot dispute a payment with status '{locked_payment.status}'."
        })

    locked_payment.status = 'disputed'
    locked_payment.save(update_fields=['status', 'updated_at'])
    return locked_payment


@transaction.atomic
def flag_stale_cash_payments(hours=24):
    """
    Marks pending cash payments as 'disputed' when only one side has confirmed
    and that confirmation (updated_at) is older than the given number of hours.
    Does not touch unconfirmed, paid, already-disputed, or online payments.
    Returns the number of flagged payments.
    """
    if hours < 0:
        raise ValueError("hours must be non-negative.")

    cutoff = timezone.now() - timedelta(hours=hours)
    one_side_confirmed = (
        Q(worker_cash_confirmed=True, client_cash_confirmed=False)
        | Q(worker_cash_confirmed=False, client_cash_confirmed=True)
    )
    stale_ids = list(
        Payment.objects.select_for_update()
        .filter(
            one_side_confirmed,
            method='cash',
            status='pending',
            updated_at__lt=cutoff,
        )
        .values_list('id', flat=True)
    )
    if not stale_ids:
        return 0

    return Payment.objects.filter(id__in=stale_ids).update(
        status='disputed',
        updated_at=timezone.now(),
    )
