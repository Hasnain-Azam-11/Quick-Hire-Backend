from django.db.models import Q
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from . import services
from .models import Payment, Payout, WorkerDue
from .permissions import IsPaymentClient, IsPaymentParty, IsPaymentWorker, IsWorkerUser
from .serializers import (
    PayOnlineSerializer,
    PaymentDetailSerializer,
    PayoutSerializer,
    WorkerDueSerializer,
)


class PaymentListView(generics.ListAPIView):
    serializer_class = PaymentDetailSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        qs = Payment.objects.select_related(
            'service_request__client__user',
            'service_request__category',
            'service_request__assigned_worker__client_profile__user',
        )

        role = self.request.query_params.get('role')
        if role == 'client':
            qs = qs.filter(service_request__client__user=user)
        elif role == 'worker':
            qs = qs.filter(service_request__assigned_worker__client_profile__user=user)
        else:
            qs = qs.filter(
                Q(service_request__client__user=user)
                | Q(service_request__assigned_worker__client_profile__user=user)
            )

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)

        method_param = self.request.query_params.get('method')
        if method_param:
            qs = qs.filter(method=method_param)

        return qs


class PayOnlineView(generics.GenericAPIView):
    queryset = Payment.objects.select_related(
        'service_request__client__user',
        'service_request__category',
        'service_request__assigned_worker__client_profile__user',
    )
    serializer_class = PayOnlineSerializer
    permission_classes = [permissions.IsAuthenticated, IsPaymentClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        payment = self.get_object()
        in_serializer = self.get_serializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        updated_payment = services.pay_online(payment=payment)
        out_serializer = PaymentDetailSerializer(updated_payment)
        return Response(out_serializer.data, status=status.HTTP_200_OK)


class WorkerConfirmCashView(generics.GenericAPIView):
    queryset = Payment.objects.select_related(
        'service_request__client__user',
        'service_request__category',
        'service_request__assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsPaymentWorker]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        payment = self.get_object()
        updated_payment = services.worker_confirm_cash(payment=payment)
        return Response(PaymentDetailSerializer(updated_payment).data, status=status.HTTP_200_OK)


class ClientConfirmCashView(generics.GenericAPIView):
    queryset = Payment.objects.select_related(
        'service_request__client__user',
        'service_request__category',
        'service_request__assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsPaymentClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        payment = self.get_object()
        updated_payment = services.client_confirm_cash(payment=payment)
        return Response(PaymentDetailSerializer(updated_payment).data, status=status.HTTP_200_OK)


class DisputePaymentView(generics.GenericAPIView):
    queryset = Payment.objects.select_related(
        'service_request__client__user',
        'service_request__category',
        'service_request__assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsPaymentParty]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        payment = self.get_object()
        updated_payment = services.dispute_payment(payment=payment)
        return Response(PaymentDetailSerializer(updated_payment).data, status=status.HTTP_200_OK)


class MyDuesListView(generics.ListAPIView):
    serializer_class = WorkerDueSerializer
    permission_classes = [permissions.IsAuthenticated, IsWorkerUser]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        worker_bio = self.request.user.client_profile.worker_bio
        qs = WorkerDue.objects.select_related('payment').filter(worker=worker_bio)

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)

        due_type_param = self.request.query_params.get('due_type')
        if due_type_param:
            qs = qs.filter(due_type=due_type_param)

        return qs


class MyPayoutsListView(generics.ListAPIView):
    serializer_class = PayoutSerializer
    permission_classes = [permissions.IsAuthenticated, IsWorkerUser]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        worker_bio = self.request.user.client_profile.worker_bio
        qs = Payout.objects.filter(worker=worker_bio)

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)

        payout_type_param = self.request.query_params.get('payout_type')
        if payout_type_param:
            qs = qs.filter(payout_type=payout_type_param)

        return qs
