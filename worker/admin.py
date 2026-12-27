from django.contrib import admin
from .models import WorkerBio


@admin.register(WorkerBio)
class WorkerBioAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'client_profile', 'category', 'city', 'worker_type',
        'verification_status', 'is_verified', 'is_available', 'average_rating',
    ]
    list_filter = ['worker_type', 'verification_status', 'is_verified', 'is_available', 'city', 'category']
    search_fields = ['client_profile__user__username', 'cnic', 'city', 'area']
