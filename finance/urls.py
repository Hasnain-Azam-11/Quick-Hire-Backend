from django.urls import path

from .views import (
    ClientConfirmCashView,
    DisputePaymentView,
    MyDuesListView,
    MyPayoutsListView,
    PayOnlineView,
    PaymentListView,
    WorkerConfirmCashView,
)

urlpatterns = [
    path('payments/', PaymentListView.as_view(), name='finance-payment-list'),
    path('payments/<int:pk>/pay-online/', PayOnlineView.as_view(), name='finance-pay-online'),
    path(
        'payments/<int:pk>/worker-confirm-cash/',
        WorkerConfirmCashView.as_view(),
        name='finance-worker-confirm-cash',
    ),
    path(
        'payments/<int:pk>/client-confirm-cash/',
        ClientConfirmCashView.as_view(),
        name='finance-client-confirm-cash',
    ),
    path(
        'payments/<int:pk>/dispute/',
        DisputePaymentView.as_view(),
        name='finance-dispute-payment',
    ),
    path('my-dues/', MyDuesListView.as_view(), name='finance-my-dues'),
    path('my-payouts/', MyPayoutsListView.as_view(), name='finance-my-payouts'),
]
