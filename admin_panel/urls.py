from django.urls import path

from .views import (
    AdminCategoryDetailView,
    AdminCategoryListCreateView,
    AdminFinancePaymentListView,
    AdminPayoutListCreateView,
    AdminPayoutMarkPaidView,
    AdminStaffListCreateView,
    AdminWorkerDueListView,
    AdminWorkerDueSettleView,
    DispatchAlertListView,
    DispatchAssignWorkerView,
    DispatchLiveListView,
    PendingWorkerListView,
    WorkerApproveView,
    WorkerRejectView,
)

urlpatterns = [
    path('categories/', AdminCategoryListCreateView.as_view(), name='admin-category-list-create'),
    path(
        'categories/<int:pk>/',
        AdminCategoryDetailView.as_view(),
        name='admin-category-detail',
    ),
    path('workers/pending/', PendingWorkerListView.as_view(), name='admin-workers-pending'),
    path('workers/<int:pk>/approve/', WorkerApproveView.as_view(), name='admin-worker-approve'),
    path('workers/<int:pk>/reject/', WorkerRejectView.as_view(), name='admin-worker-reject'),
    path('staff/', AdminStaffListCreateView.as_view(), name='admin-staff-list-create'),
    path('dispatch/alerts/', DispatchAlertListView.as_view(), name='admin-dispatch-alerts'),
    path('dispatch/live/', DispatchLiveListView.as_view(), name='admin-dispatch-live'),
    path(
        'dispatch/requests/<int:pk>/assign/',
        DispatchAssignWorkerView.as_view(),
        name='admin-dispatch-assign',
    ),
    path('finance/payments/', AdminFinancePaymentListView.as_view(), name='admin-finance-payments'),
    path('finance/dues/', AdminWorkerDueListView.as_view(), name='admin-finance-dues'),
    path(
        'finance/dues/<int:pk>/settle/',
        AdminWorkerDueSettleView.as_view(),
        name='admin-finance-due-settle',
    ),
    path('finance/payouts/', AdminPayoutListCreateView.as_view(), name='admin-finance-payouts'),
    path(
        'finance/payouts/<int:pk>/mark-paid/',
        AdminPayoutMarkPaidView.as_view(),
        name='admin-finance-payout-mark-paid',
    ),
]
