from django.urls import path

from .views import (
    OfferAcceptView,
    OpenServiceRequestListView,
    PublicCategoryListView,
    ServiceRequestCancelView,
    ServiceRequestCompleteView,
    ServiceRequestDetailView,
    ServiceRequestFallbackView,
    ServiceRequestListCreateView,
    ServiceRequestOfferListCreateView,
    ServiceRequestReviewView,
    ServiceRequestStartView,
)

urlpatterns = [
    path('categories/', PublicCategoryListView.as_view(), name='hiring-category-list'),
    path('requests/', ServiceRequestListCreateView.as_view(), name='hiring-request-list-create'),
    path('requests/<int:pk>/', ServiceRequestDetailView.as_view(), name='hiring-request-detail'),
    path(
        'requests/<int:pk>/fallback/',
        ServiceRequestFallbackView.as_view(),
        name='hiring-request-fallback',
    ),
    path(
        'requests/<int:pk>/cancel/',
        ServiceRequestCancelView.as_view(),
        name='hiring-request-cancel',
    ),
    path(
        'requests/<int:pk>/offers/',
        ServiceRequestOfferListCreateView.as_view(),
        name='hiring-request-offers',
    ),
    path(
        'requests/<int:pk>/offers/<int:offer_id>/accept/',
        OfferAcceptView.as_view(),
        name='hiring-offer-accept',
    ),
    path(
        'requests/<int:pk>/start/',
        ServiceRequestStartView.as_view(),
        name='hiring-request-start',
    ),
    path(
        'requests/<int:pk>/complete/',
        ServiceRequestCompleteView.as_view(),
        name='hiring-request-complete',
    ),
    path(
        'requests/<int:pk>/review/',
        ServiceRequestReviewView.as_view(),
        name='hiring-request-review',
    ),
    path('open-requests/', OpenServiceRequestListView.as_view(), name='hiring-open-requests'),
]
