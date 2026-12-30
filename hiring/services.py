"""Business logic services for the hiring app (Auto-Assign, Bidding, Lifecycle, Reviews)."""
from datetime import datetime, time as dt_time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from finance.models import Payment
from worker.models import WorkerBio
from .models import Offer, Review, ServiceRequest

DISPATCH_TIMEOUT_MINUTES = 15
SLOT_BUFFER_HOURS = 2
FREELANCER_COMMISSION_RATE = Decimal('15.00')


@transaction.atomic
def create_service_request(
    *,
    client_profile,
    category,
    tier,
    description,
    city,
    area,
    address,
    scheduled_date,
    scheduled_time,
    payment_method,
    offered_price=None,
):
    """
    Creates a unified ServiceRequest:
      - Pro tier: locks fixed category price and auto-assigns least-busy verified Team Member
        in the same city & category (or sets status='waiting_client_fallback' if all busy).
      - Freelancer tier: opens request for anonymous bidding with a 15-minute Dispatcher alert timer.
    """
    now = timezone.now()

    if tier == 'pro':
        candidate_ids = list(
            WorkerBio.objects.select_for_update()
            .filter(
                worker_type='team',
                verification_status='approved',
                is_verified=True,
                is_available=True,
                city=city,
                category=category,
            )
            .exclude(client_profile=client_profile)
            .order_by('id')
            .values_list('id', flat=True)
        )

        candidate = None
        if candidate_ids:
            new_dt = datetime.combine(scheduled_date, scheduled_time)
            day_start = datetime.combine(scheduled_date, dt_time.min)
            day_end = datetime.combine(scheduled_date, dt_time.max)
            window_start = max(new_dt - timedelta(hours=SLOT_BUFFER_HOURS), day_start).time()
            window_end = min(new_dt + timedelta(hours=SLOT_BUFFER_HOURS), day_end).time()

            busy_worker_ids = set(
                ServiceRequest.objects.filter(
                    assigned_worker_id__in=candidate_ids,
                    scheduled_date=scheduled_date,
                    status__in=['assigned', 'in_progress'],
                    scheduled_time__gte=window_start,
                    scheduled_time__lte=window_end,
                ).values_list('assigned_worker_id', flat=True)
            )
            free_candidate_ids = [wid for wid in candidate_ids if wid not in busy_worker_ids]

            if free_candidate_ids:
                candidate = (
                    WorkerBio.objects.select_related('client_profile__user')
                    .filter(id__in=free_candidate_ids)
                    .annotate(
                        tasks_on_date=Count(
                            'assigned_requests',
                            filter=Q(
                                assigned_requests__scheduled_date=scheduled_date,
                                assigned_requests__status__in=['assigned', 'in_progress', 'completed'],
                            ),
                        )
                    )
                    .order_by('tasks_on_date', 'id')
                    .first()
                )

        if candidate is not None:
            return ServiceRequest.objects.create(
                client=client_profile,
                category=category,
                assigned_worker=candidate,
                assigned_by=None,
                tier='pro',
                description=description,
                city=city,
                area=area,
                address=address,
                scheduled_date=scheduled_date,
                scheduled_time=scheduled_time,
                payment_method=payment_method,
                offered_price=None,
                agreed_price=category.pro_fixed_price,
                price_unit=category.price_unit,
                status='assigned',
                assigned_at=now,
            )

        return ServiceRequest.objects.create(
            client=client_profile,
            category=category,
            tier='pro',
            description=description,
            city=city,
            area=area,
            address=address,
            scheduled_date=scheduled_date,
            scheduled_time=scheduled_time,
            payment_method=payment_method,
            offered_price=None,
            agreed_price=category.pro_fixed_price,
            price_unit=category.price_unit,
            status='waiting_client_fallback',
        )

    return ServiceRequest.objects.create(
        client=client_profile,
        category=category,
        tier='freelancer',
        description=description,
        city=city,
        area=area,
        address=address,
        scheduled_date=scheduled_date,
        scheduled_time=scheduled_time,
        payment_method=payment_method,
        offered_price=offered_price,
        agreed_price=None,
        price_unit=category.price_unit,
        status='open_for_bids',
        timeout_alert_at=now + timedelta(minutes=DISPATCH_TIMEOUT_MINUTES),
    )


@transaction.atomic
def handle_fallback_decision(*, service_request, allow_freelancer, offered_price=None):
    """
    Processes Client's fallback decision on a Pro request in 'waiting_client_fallback':
      - allow_freelancer=True  -> switches to 'open_for_bids' with 15-min Dispatcher timeout.
      - allow_freelancer=False -> cancels the request.
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .select_related('category')
        .get(pk=service_request.pk)
    )

    if locked_request.status != 'waiting_client_fallback':
        raise ValidationError({
            'detail': "Fallback decision is only allowed when status is 'waiting_client_fallback'."
        })

    if allow_freelancer:
        opening_price = (
            offered_price
            if offered_price is not None
            else (locked_request.agreed_price or locked_request.category.pro_fixed_price)
        )
        locked_request.allow_freelancer_fallback = True
        locked_request.offered_price = opening_price
        locked_request.agreed_price = None
        locked_request.status = 'open_for_bids'
        locked_request.timeout_alert_at = timezone.now() + timedelta(
            minutes=DISPATCH_TIMEOUT_MINUTES
        )
        locked_request.save(update_fields=[
            'allow_freelancer_fallback',
            'offered_price',
            'agreed_price',
            'status',
            'timeout_alert_at',
            'updated_at',
        ])
    else:
        locked_request.allow_freelancer_fallback = False
        locked_request.status = 'cancelled'
        locked_request.timeout_alert_at = None
        locked_request.save(update_fields=[
            'allow_freelancer_fallback',
            'status',
            'timeout_alert_at',
            'updated_at',
        ])

    return locked_request


CANCELLABLE_REQUEST_STATUSES = {'waiting_client_fallback', 'open_for_bids', 'assigned'}


@transaction.atomic
def cancel_service_request(*, service_request):
    """
    Cancels a ServiceRequest before work starts ('waiting_client_fallback',
    'open_for_bids', or 'assigned'), clears timeout_alert_at, and rejects any
    remaining pending offers on that request.
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )

    if locked_request.status not in CANCELLABLE_REQUEST_STATUSES:
        raise ValidationError({
            'detail': (
                f"Cannot cancel a request with status '{locked_request.status}'. "
                "Requests can only be cancelled before work starts."
            )
        })

    locked_request.status = 'cancelled'
    locked_request.timeout_alert_at = None
    locked_request.save(update_fields=['status', 'timeout_alert_at', 'updated_at'])

    locked_request.offers.filter(status='pending').update(status='rejected')

    return locked_request


@transaction.atomic
def submit_offer(*, service_request, worker_bio, proposed_price=None, message=''):
    """
    Creates a pending Offer from a verified Freelancer on an 'open_for_bids' request.
    If proposed_price is omitted, defaults to the client's offered_price.
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )

    if locked_request.status != 'open_for_bids':
        raise ValidationError({
            'detail': "Offers can only be submitted on requests with status 'open_for_bids'."
        })

    if locked_request.client_id == worker_bio.client_profile_id:
        raise ValidationError({
            'detail': "You cannot submit an offer on your own service request."
        })

    if worker_bio.city != locked_request.city:
        raise ValidationError({
            'detail': "You can only submit offers for requests in your registered city."
        })

    if worker_bio.category_id != locked_request.category_id:
        raise ValidationError({
            'detail': "You can only submit offers for requests matching your skill category."
        })

    if Offer.objects.filter(
        service_request=locked_request,
        worker=worker_bio,
        status='pending',
    ).exists():
        raise ValidationError({
            'detail': "You already have a pending offer on this request."
        })

    final_price = proposed_price if proposed_price is not None else locked_request.offered_price
    if final_price is None:
        raise ValidationError({
            'proposed_price': "Proposed price is required when the request has no opening price."
        })

    return Offer.objects.create(
        service_request=locked_request,
        worker=worker_bio,
        proposed_price=final_price,
        message=message,
        status='pending',
    )


@transaction.atomic
def accept_offer(*, service_request, offer):
    """
    Atomically accepts a pending Offer on an 'open_for_bids' ServiceRequest:
      - Winning offer -> 'accepted'
      - All other pending offers on the same request -> 'rejected'
      - ServiceRequest -> status='assigned', assigned_worker, agreed_price,
        assigned_at=now, timeout_alert_at=None.
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )
    locked_offer = (
        Offer.objects.select_for_update()
        .select_related('worker__client_profile__user')
        .get(pk=offer.pk)
    )

    if locked_offer.service_request_id != locked_request.pk:
        raise ValidationError({'detail': "Offer does not belong to this service request."})

    if locked_request.status != 'open_for_bids':
        raise ValidationError({
            'detail': "Offers can only be accepted when request status is 'open_for_bids'."
        })

    if locked_offer.status != 'pending':
        raise ValidationError({
            'detail': f"Cannot accept an offer with status '{locked_offer.status}'."
        })

    worker = locked_offer.worker
    if not (worker.is_verified and worker.verification_status == 'approved'):
        raise ValidationError({
            'detail': "This worker is no longer verified and cannot be assigned."
        })

    locked_offer.status = 'accepted'
    locked_offer.save(update_fields=['status'])

    locked_request.offers.filter(status='pending').exclude(pk=locked_offer.pk).update(
        status='rejected'
    )

    locked_request.assigned_worker = worker
    locked_request.assigned_by = None
    locked_request.agreed_price = locked_offer.proposed_price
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

    return locked_request


@transaction.atomic
def start_service_request(*, service_request):
    """Transitions an 'assigned' ServiceRequest to 'in_progress'."""
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )

    if locked_request.status != 'assigned':
        raise ValidationError({
            'detail': "Only requests with status 'assigned' can be started."
        })

    locked_request.status = 'in_progress'
    locked_request.save(update_fields=['status', 'updated_at'])
    return locked_request


@transaction.atomic
def complete_service_request(*, service_request):
    """
    Transitions an 'in_progress' ServiceRequest to 'completed' and auto-creates
    its 1:1 finance.Payment record:
      - Freelancer: 15% platform commission, 85% worker_earning.
      - Team Member (salaried): 0% commission_rate, 0.00 worker_earning (100% company revenue).
    Returns (updated_request, payment).
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )

    if locked_request.status != 'in_progress':
        raise ValidationError({
            'detail': "Only requests with status 'in_progress' can be completed."
        })

    if locked_request.assigned_worker_id is None or locked_request.agreed_price is None:
        raise ValidationError({
            'detail': "Cannot complete a request without an assigned worker and agreed price."
        })

    locked_request.status = 'completed'
    locked_request.completed_at = timezone.now()
    locked_request.save(update_fields=['status', 'completed_at', 'updated_at'])

    amount = locked_request.agreed_price
    if locked_request.assigned_worker.worker_type == 'team':
        commission_rate = Decimal('0.00')
        commission_amount = Decimal('0.00')
        worker_earning = Decimal('0.00')
    else:
        commission_rate = FREELANCER_COMMISSION_RATE
        commission_amount = (
            amount * (commission_rate / Decimal('100'))
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        worker_earning = (amount - commission_amount).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    payment, _ = Payment.objects.get_or_create(
        service_request=locked_request,
        defaults={
            'amount': amount,
            'commission_rate': commission_rate,
            'commission_amount': commission_amount,
            'worker_earning': worker_earning,
            'method': locked_request.payment_method,
            'status': 'pending',
        },
    )

    return locked_request, payment


@transaction.atomic
def submit_review(*, service_request, rating, comment=''):
    """
    Creates a 1-5 star Review after the job is completed and payment is paid,
    and atomically recalculates WorkerBio.average_rating.
    """
    locked_request = (
        ServiceRequest.objects.select_for_update()
        .get(pk=service_request.pk)
    )

    if locked_request.status != 'completed':
        raise ValidationError({
            'detail': "You can only review a completed service request."
        })

    if locked_request.assigned_worker_id is None:
        raise ValidationError({
            'detail': "No worker is assigned to this service request."
        })

    payment = Payment.objects.filter(service_request=locked_request).first()
    if payment is None or payment.status != 'paid':
        raise ValidationError({
            'detail': "Payment must be completed before submitting a review."
        })

    if Review.objects.filter(service_request=locked_request).exists():
        raise ValidationError({
            'detail': "A review has already been submitted for this service request."
        })

    worker = WorkerBio.objects.select_for_update().get(pk=locked_request.assigned_worker_id)

    review = Review.objects.create(
        service_request=locked_request,
        client=locked_request.client,
        worker=worker,
        rating=rating,
        comment=comment,
    )

    avg_rating = Review.objects.filter(worker=worker).aggregate(avg=Avg('rating'))['avg']
    worker.average_rating = Decimal(str(avg_rating)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    worker.save(update_fields=['average_rating', 'updated_at'])

    return review
