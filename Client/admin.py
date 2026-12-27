from django.contrib import admin
from .models import ClientProfile


@admin.register(ClientProfile)
class ClientProfileAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'phone_number', 'average_rating', 'created_at']
    search_fields = ['user__username', 'user__email', 'phone_number']
