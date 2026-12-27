from django.contrib import admin
from .models import ServiceCategory


@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'slug', 'pro_fixed_price', 'price_unit', 'is_active']
    list_filter = ['is_active', 'price_unit']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
