from django.contrib import admin
from .models import Offer, Review, ServiceRequest


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'client', 'category', 'tier', 'city', 'payment_method',
        'agreed_price', 'status', 'assigned_worker', 'scheduled_date',
    ]
    list_filter = ['tier', 'status', 'payment_method', 'city', 'category']
    search_fields = ['client__user__username', 'assigned_worker__client_profile__user__username', 'city', 'area']


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ['id', 'service_request', 'worker', 'proposed_price', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['worker__client_profile__user__username']


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['id', 'service_request', 'client', 'worker', 'rating', 'created_at']
    list_filter = ['rating']
    search_fields = ['client__user__username', 'worker__client_profile__user__username']
