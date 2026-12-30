from django.contrib.auth.models import User
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from finance import services as finance_services
from finance.models import Payment, Payout, WorkerDue
from hiring.models import ServiceRequest
from worker.models import WorkerBio
from . import services
from .models import ServiceCategory
from .permissions import IsDispatcher, IsFinanceAdmin, IsSuperAdmin
from .serializers import (
    AdminDispatchRequestSerializer,
    AdminFinancePaymentSerializer,
    AdminPayoutCreateSerializer,
    AdminPayoutSerializer,
    AdminServiceCategorySerializer,
    AdminWorkerDetailSerializer,
    AdminWorkerDueSerializer,
    DispatchAssignSerializer,
    StaffCreateSerializer,
    StaffUserSerializer,
    WorkerApproveSerializer,
)


class AdminCategoryListCreateView(generics.ListCreateAPIView):
    serializer_class = AdminServiceCategorySerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = ServiceCategory.objects.all()
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            lowered = is_active.strip().lower()
            if lowered == 'true':
                qs = qs.filter(is_active=True)
            elif lowered == 'false':
                qs = qs.filter(is_active=False)
        return qs


class AdminCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ServiceCategory.objects.all()
    serializer_class = AdminServiceCategorySerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {
                    'detail': (
                        "Cannot delete a category referenced by existing workers or "
                        "service requests. Deactivate it with is_active=false instead."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PendingWorkerListView(generics.ListAPIView):
    serializer_class = AdminWorkerDetailSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        qs = (
            WorkerBio.objects.select_related('client_profile__user', 'category', 'approved_by')
            .filter(verification_status='pending')
            .order_by('created_at', 'id')
        )
        city = self.request.query_params.get('city')
        if city:
            qs = qs.filter(city__iexact=city.strip())

        category_id = self.request.query_params.get('category')
        if category_id:
            if category_id.isdigit():
                qs = qs.filter(category_id=int(category_id))
            else:
                return WorkerBio.objects.none()

        return qs


class WorkerApproveView(generics.GenericAPIView):
    queryset = WorkerBio.objects.select_related('client_profile__user', 'category', 'approved_by')
    serializer_class = WorkerApproveSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        worker_bio = self.get_object()
        in_serializer = self.get_serializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        updated_worker = services.approve_worker(
            worker_bio=worker_bio,
            admin_user=request.user,
            worker_type=in_serializer.validated_data['worker_type'],
            monthly_salary=in_serializer.validated_data.get('monthly_salary'),
        )
        return Response(
            AdminWorkerDetailSerializer(updated_worker).data,
            status=status.HTTP_200_OK,
        )


class WorkerRejectView(generics.GenericAPIView):
    queryset = WorkerBio.objects.select_related('client_profile__user', 'category', 'approved_by')
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        worker_bio = self.get_object()
        updated_worker = services.reject_worker(worker_bio=worker_bio)
        return Response(
            AdminWorkerDetailSerializer(updated_worker).data,
            status=status.HTTP_200_OK,
        )


class AdminStaffListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return StaffCreateSerializer
        return StaffUserSerializer

    def get_queryset(self):
        qs = User.objects.filter(is_staff=True).prefetch_related('groups').order_by('id')
        role = self.request.query_params.get('role')
        if role:
            qs = qs.filter(groups__name=role.strip())
        return qs

    def create(self, request, *args, **kwargs):
        in_serializer = StaffCreateSerializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        user = services.create_staff_user(**in_serializer.validated_data)
        return Response(StaffUserSerializer(user).data, status=status.HTTP_201_CREATED)


ACTIVE_DISPATCH_STATUSES = [
    'waiting_client_fallback',
    'open_for_bids',
    'assigned',
    'in_progress',
]


class DispatchAlertListView(generics.ListAPIView):
    """Unassigned open_for_bids requests whose 15-minute Dispatcher timeout has elapsed (BR-6)."""

    serializer_class = AdminDispatchRequestSerializer
    permission_classes = [permissions.IsAuthenticated, IsDispatcher]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        qs = (
            ServiceRequest.objects.select_related(
                'client__user',
                'category',
                'assigned_worker__client_profile__user',
                'assigned_by',
            )
            .filter(
                status='open_for_bids',
                assigned_worker__isnull=True,
                timeout_alert_at__isnull=False,
                timeout_alert_at__lte=timezone.now(),
            )
            .order_by('timeout_alert_at', 'id')
        )

        city = self.request.query_params.get('city')
        if city:
            qs = qs.filter(city__iexact=city.strip())

        category_id = self.request.query_params.get('category')
        if category_id:
            if category_id.isdigit():
                qs = qs.filter(category_id=int(category_id))
            else:
                return ServiceRequest.objects.none()

        return qs


class DispatchLiveListView(generics.ListAPIView):
    """Live operations board of active service requests for Dispatchers."""

    serializer_class = AdminDispatchRequestSerializer
    permission_classes = [permissions.IsAuthenticated, IsDispatcher]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        qs = ServiceRequest.objects.select_related(
            'client__user',
            'category',
            'assigned_worker__client_profile__user',
            'assigned_by',
        )

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.strip())
        else:
            qs = qs.filter(status__in=ACTIVE_DISPATCH_STATUSES)

        city = self.request.query_params.get('city')
        if city:
            qs = qs.filter(city__iexact=city.strip())

        tier = self.request.query_params.get('tier')
        if tier:
            qs = qs.filter(tier=tier.strip())

        category_id = self.request.query_params.get('category')
        if category_id:
            if category_id.isdigit():
                qs = qs.filter(category_id=int(category_id))
            else:
                return ServiceRequest.objects.none()

        return qs.order_by('scheduled_date', 'scheduled_time', 'id')


class DispatchAssignWorkerView(generics.GenericAPIView):
    """Manual assignment or reassignment of a worker by Dispatcher / Super Admin (FR-7)."""

    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
        'assigned_by',
    )
    serializer_class = DispatchAssignSerializer
    permission_classes = [permissions.IsAuthenticated, IsDispatcher]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        in_serializer = self.get_serializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        updated_request = services.dispatch_assign_worker(
            service_request=service_request,
            worker_bio=in_serializer.validated_data['worker'],
            dispatcher_user=request.user,
            agreed_price=in_serializer.validated_data.get('agreed_price'),
        )
        return Response(
            AdminDispatchRequestSerializer(updated_request).data,
            status=status.HTTP_200_OK,
        )


class AdminFinancePaymentListView(generics.ListAPIView):
    """All payments ledger for Finance Admin; auto-flags stale one-side cash confirmations."""

    serializer_class = AdminFinancePaymentSerializer
    permission_classes = [permissions.IsAuthenticated, IsFinanceAdmin]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        finance_services.flag_stale_cash_payments()

        qs = Payment.objects.select_related(
            'service_request__client__user',
            'service_request__category',
            'service_request__assigned_worker__client_profile__user',
        )

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.strip())

        method_param = self.request.query_params.get('method')
        if method_param:
            qs = qs.filter(method=method_param.strip())

        tier_param = self.request.query_params.get('tier')
        if tier_param:
            qs = qs.filter(service_request__tier=tier_param.strip())

        return qs


class AdminWorkerDueListView(generics.ListAPIView):
    """All worker cash dues ledger for Finance Admin."""

    serializer_class = AdminWorkerDueSerializer
    permission_classes = [permissions.IsAuthenticated, IsFinanceAdmin]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        qs = WorkerDue.objects.select_related(
            'payment',
            'worker__client_profile__user',
            'settled_by',
        )

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.strip())

        due_type_param = self.request.query_params.get('due_type')
        if due_type_param:
            qs = qs.filter(due_type=due_type_param.strip())

        worker_id = self.request.query_params.get('worker')
        if worker_id:
            if worker_id.isdigit():
                qs = qs.filter(worker_id=int(worker_id))
            else:
                return WorkerDue.objects.none()

        return qs


class AdminWorkerDueSettleView(generics.GenericAPIView):
    """Marks an unpaid WorkerDue as 'settled' after Finance Admin verifies cash deposit."""

    queryset = WorkerDue.objects.select_related(
        'payment',
        'worker__client_profile__user',
        'settled_by',
    )
    permission_classes = [permissions.IsAuthenticated, IsFinanceAdmin]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        worker_due = self.get_object()
        updated_due = services.settle_worker_due(
            worker_due=worker_due,
            finance_user=request.user,
        )
        return Response(AdminWorkerDueSerializer(updated_due).data, status=status.HTTP_200_OK)


class AdminPayoutListCreateView(generics.ListCreateAPIView):
    """Lists payouts and creates Team monthly salaries or Freelancer payouts."""

    permission_classes = [permissions.IsAuthenticated, IsFinanceAdmin]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return AdminPayoutCreateSerializer
        return AdminPayoutSerializer

    def get_queryset(self):
        qs = Payout.objects.select_related('worker__client_profile__user', 'processed_by')

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.strip())

        payout_type_param = self.request.query_params.get('payout_type')
        if payout_type_param:
            qs = qs.filter(payout_type=payout_type_param.strip())

        period_month = self.request.query_params.get('period_month')
        if period_month:
            qs = qs.filter(period_month=period_month.strip())

        worker_id = self.request.query_params.get('worker')
        if worker_id:
            if worker_id.isdigit():
                qs = qs.filter(worker_id=int(worker_id))
            else:
                return Payout.objects.none()

        return qs

    def create(self, request, *args, **kwargs):
        in_serializer = AdminPayoutCreateSerializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        payout = services.create_payout(
            worker_bio=in_serializer.validated_data['worker'],
            payout_type=in_serializer.validated_data['payout_type'],
            amount=in_serializer.validated_data.get('amount'),
            period_month=in_serializer.validated_data.get('period_month'),
        )
        return Response(AdminPayoutSerializer(payout).data, status=status.HTTP_201_CREATED)


class AdminPayoutMarkPaidView(generics.GenericAPIView):
    """Marks a pending Payout as 'paid', recording processed_by and paid_at."""

    queryset = Payout.objects.select_related('worker__client_profile__user', 'processed_by')
    permission_classes = [permissions.IsAuthenticated, IsFinanceAdmin]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        payout = self.get_object()
        updated_payout = services.mark_payout_paid(
            payout=payout,
            finance_user=request.user,
        )
        return Response(AdminPayoutSerializer(updated_payout).data, status=status.HTTP_200_OK)
