"""
URL configuration for config project.
"""
from django.contrib import admin
from django.urls import path, include

from Client.views import LoginView
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('Client/', include('Client.urls')),
    path('api-token-auth/', LoginView.as_view(), name='login'),
    path('worker/', include('worker.urls')),
    path('hiring/', include('hiring.urls')),
    path('admin-panel/', include('admin_panel.urls')),
    path('finance/', include('finance.urls')),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)