from django.urls import path

from .views import WorkerAvailabilityView, WorkerBioCreateView, WorkerBioMeView

urlpatterns = [
    path('bio/', WorkerBioCreateView.as_view(), name='worker-bio-create'),
    path('bio/me/', WorkerBioMeView.as_view(), name='worker-bio-me'),
    path('availability/', WorkerAvailabilityView.as_view(), name='worker-availability'),
]
