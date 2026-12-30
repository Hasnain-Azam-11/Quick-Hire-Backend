"""Business logic services for the admin_panel app (Verification, Dispatch, Finance Ops)."""
from datetime import datetime, time as dt_time, timedelta

from django.contrib.auth.models import Group, User
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from finance.models import Payout, WorkerDue
from hiring.models import ServiceRequest
from hiring.services import SLOT_BUFFER_HOURS
from worker.models import WorkerBio

DISPATCHABLE_REQUEST_STATUSES = {'waiting_client_fallback', 'open_for_bids', 'assigned'}


@transaction.atomic
def approve_worker(*, worker_bio, admin_user, worker_type, monthly_salary=None):
    """
    Approves a pending WorkerBio application as either 'team' (with monthly_salary)
    or 'freelancer' (monthly_salary forced to None), recording approved_by.
    """
    locked_worker = WorkerBio.objects.select_for_update().get(pk=worker_bio.pk)

    if locked_worker.verification_status != 'pending':
        raise ValidationError({
            'detail': (
                f"Cannot approve a worker with verification_status "
                f"'{locked_worker.verification_status}'."
            )
        })

    if locked_worker.category_id is None or not locked_worker.category.is_active:
        raise ValidationError({
            'detail': "Worker must belong to an active service category before approval."
        })

    locked_worker.worker_type = worker_type
    locked_worker.monthly_salary = monthly_salary if worker_type == 'team' else None
    locked_worker.verification_status = 'approved'
    locked_worker.is_verified = True
    locked_worker.approved_by = admin_user
    locked_worker.save(update_fields=[
        'worker_type',
        'monthly_salary',
        'verification_status',
        'is_verified',
        'approved_by',
        'updated_at',
    ])
    return locked_worker


@transaction.atomic
def reject_worker(*, worker_bio):
    """Rejects a pending WorkerBio application."""
    locked_worker = WorkerBio.objects.select_for_update().get(pk=worker_bio.pk)

    if locked_worker.verification_status != 'pending':
        raise ValidationError({
            'detail': (
                f"Cannot reject a worker with verification_status "
                f"'{locked_worker.verification_status}'."
            )
        })

    locked_worker.verification_status = 'rejected'
    locked_worker.is_verified = False
    locked_worker.approved_by = None
    locked_worker.monthly_salary = None
    locked_worker.save(update_fields=[
        'verification_status',
        'is_verified',
        'approved_by',
        'monthly_salary',
        'updated_at',
    ])
    return locked_worker


@transaction.atomic
def create_staff_user(*, username, email, password, role, first_name='', last_name=''):
    """
    Creates a staff User (is_staff=True, is_superuser=False) and assigns them
    to the requested Django auth.Group ('Super Admin', 'Dispatcher', or 'Finance').
    """
    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        is_staff=True,
        is_superuser=False,
        is_active=True,
    )
    group, _ = Group.objects.get_or_create(name=role)
    user.groups.add(group)
    return user


@transaction.atomic
def dispatch_assign_worker(*, service_request, worker_bio, dispatcher_user, agreed_price=None):
    """
    Manually assigns or reassigns a verified WorkerBio to a ServiceRequest (FR-7):
      - Locks both ServiceRequest and WorkerBio without nullable select_related (PostgreSQL-safe).
      - Enforces request status, verification, city/category match, non-self, and +/-2h slot buffer.
      - Sets assigned_by=dispatcher_user, clears timeout_alert_at, and rejects remaining pending offers.
    """
    locked_request = ServiceRequest.objects.select_for_update().get(pk=service_request.pk)
    locked_worker = WorkerBio.objects.select_for_update().get(pk=worker_bio.pk)

    if locked_request.status not in DISPATCHABLE_REQUEST_STATUSES:
        raise ValidationError({
            'detail': (
                f"Cannot assign or reassign a request with status '{locked_request.status}'."
            )
        })

    if not (locked_worker.is_verified and locked_worker.verification_status == 'approved'):
        raise ValidationError({
            'worker_id': "Only approved, verified workers can be assigned."
        })

    if locked_worker.client_profile_id == locked_request.client_id:
        raise ValidationError({
            'worker_id': "A worker cannot be assigned to their own service request."
        })

    if locked_worker.city != locked_request.city:
        raise ValidationError({
            'worker_id': "Worker city does not match the service request city."
        })

    if locked_worker.category_id != locked_request.category_id:
        raise ValidationError({
            'worker_id': "Worker skill category does not match the service request category."
        })

    new_dt = datetime.combine(locked_request.scheduled_date, locked_request.scheduled_time)
    day_start = datetime.combine(locked_request.scheduled_date, dt_time.min)
    day_end = datetime.combine(locked_request.scheduled_date, dt_time.max)
    window_start = max(new_dt - timedelta(hours=SLOT_BUFFER_HOURS), day_start).time()
    window_end = min(new_dt + timedelta(hours=SLOT_BUFFER_HOURS), day_end).time()

    has_conflict = (
        ServiceRequest.objects.filter(
            assigned_worker_id=locked_worker.pk,
            scheduled_date=locked_request.scheduled_date,
            status__in=['assigned', 'in_progress'],
            scheduled_time__gte=window_start,
            scheduled_time__lte=window_end,
        )
        .exclude(pk=locked_request.pk)
        .exists()
    )
    if has_conflict:
        raise ValidationError({
            'worker_id': "This worker already has another active job within 2 hours of this time slot."
        })

    final_price = (
        agreed_price
        if agreed_price is not None
        else (
            locked_request.agreed_price
            or locked_request.offered_price
            or locked_request.category.pro_fixed_price
        )
    )

    locked_request.assigned_worker = locked_worker
    locked_request.assigned_by = dispatcher_user
    locked_request.agreed_price = final_price
    locked_request.status = 'assigned'
    locked_request.assigned_at = timezone.now()
    locked_request.timeout_alert_at = None
    locked_request.save(update_fields=[
        'assigned_worker',
        'assigned_by',
        'agreed_price',
        'status',
        'assigned_at',
        'timeout_alert_at',
        'updated_at',
    ])

    locked_request.offers.filter(status='pending').update(status='rejected')

    return locked_request


@transaction.atomic
def settle_worker_due(*, worker_due, finance_user):
    """Marks an unpaid WorkerDue as 'settled', recording settled_by and settled_at."""
    locked_due = WorkerDue.objects.select_for_update().get(pk=worker_due.pk)

    if locked_due.status != 'unpaid':
        raise ValidationError({'detail': "This worker due has already been settled."})

    locked_due.status = 'settled'
    locked_due.settled_by = finance_user
    locked_due.settled_at = timezone.now()
    locked_due.save(update_fields=['status', 'settled_by', 'settled_at'])
    return locked_due


@transaction.atomic
def create_payout(*, worker_bio, payout_type, amount=None, period_month=None):
    """
    Creates a pending Payout for an approved, verified worker:
      - 'monthly_salary': Team Members only; defaults amount to worker.monthly_salary;
        enforces one monthly salary per (worker, period_month).
      - 'freelancer_payout': Freelancers only; requires explicit amount; period_month=None.
    """
    locked_worker = WorkerBio.objects.select_for_update().get(pk=worker_bio.pk)

    if not (locked_worker.is_verified and locked_worker.verification_status == 'approved'):
        raise ValidationError({
            'worker_id': "Payouts can only be created for approved, verified workers."
        })

    if payout_type == 'monthly_salary':
        if locked_worker.worker_type != 'team':
            raise ValidationError({
                'worker_id': "Monthly salary payouts can only be created for Team Members."
            })

        final_amount = amount if amount is not None else locked_worker.monthly_salary
        if final_amount is None or final_amount <= 0:
            raise ValidationError({
                'amount': "Monthly salary amount is required when worker has no saved monthly_salary."
            })

        if Payout.objects.filter(
            worker=locked_worker,
            payout_type='monthly_salary',
            period_month=period_month,
        ).exists():
            raise ValidationError({
                'period_month': (
                    f"A monthly salary payout already exists for this worker for {period_month}."
                )
            })
        final_month = period_month
    else:
        if locked_worker.worker_type != 'freelancer':
            raise ValidationError({
                'worker_id': "Freelancer payouts can only be created for Freelancer workers."
            })
        if amount is None or amount <= 0:
            raise ValidationError({'amount': "Amount is required for freelancer payouts."})
        final_amount = amount
        final_month = None

    try:
        return Payout.objects.create(
            worker=locked_worker,
            payout_type=payout_type,
            amount=final_amount,
            period_month=final_month,
            status='pending',
        )
    except IntegrityError:
        raise ValidationError({
            'period_month': (
                f"A monthly salary payout already exists for this worker for {period_month}."
            )
        })


@transaction.atomic
def mark_payout_paid(*, payout, finance_user):
    """Marks a pending Payout as 'paid', recording processed_by and paid_at."""
    locked_payout = Payout.objects.select_for_update().get(pk=payout.pk)

    if locked_payout.status != 'pending':
        raise ValidationError({'detail': "This payout has already been marked as paid."})

    locked_payout.status = 'paid'
    locked_payout.processed_by = finance_user
    locked_payout.paid_at = timezone.now()
    locked_payout.save(update_fields=['status', 'processed_by', 'paid_at'])
    return locked_payout
