from django.core.exceptions import ObjectDoesNotExist
from rest_framework import generics, permissions
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from .models import WorkerBio
from .workerSerializer import (
    WorkerAvailabilitySerializer,
    WorkerBioCreateSerializer,
    WorkerBioMeSerializer,
)


class WorkerBioCreateView(generics.CreateAPIView):
    queryset = WorkerBio.objects.select_related('client_profile__user', 'category')
    serializer_class = WorkerBioCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        try:
            client_profile = self.request.user.client_profile
        except ObjectDoesNotExist:
            raise PermissionDenied("Client profile does not exist.")

        if WorkerBio.objects.filter(client_profile=client_profile).exists():
            raise ValidationError({"detail": "Worker bio already exists for this account."})

        serializer.save(
            client_profile=client_profile,
            worker_type='freelancer',
            verification_status='pending',
            is_verified=False,
        )


class WorkerBioMeView(generics.RetrieveUpdateAPIView):
    serializer_class = WorkerBioMeSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        try:
            client_profile = self.request.user.client_profile
            return WorkerBio.objects.select_related('category').get(
                client_profile=client_profile
            )
        except (ObjectDoesNotExist, WorkerBio.DoesNotExist):
            raise NotFound("Worker bio does not exist. Apply first via /worker/bio/.")

    def perform_update(self, serializer):
        if serializer.instance.verification_status == 'rejected':
            serializer.save(verification_status='pending')
        else:
            serializer.save()


class WorkerAvailabilityView(generics.UpdateAPIView):
    serializer_class = WorkerAvailabilitySerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['patch', 'options']

    def get_object(self):
        try:
            client_profile = self.request.user.client_profile
            worker_bio = client_profile.worker_bio
        except (ObjectDoesNotExist, WorkerBio.DoesNotExist):
            raise NotFound("Worker bio does not exist.")

        if not (worker_bio.is_verified and worker_bio.verification_status == 'approved'):
            raise PermissionDenied("Your worker account must be approved before toggling availability.")

        if worker_bio.worker_type != 'team':
            raise PermissionDenied("Only QuickHire Team Members can toggle availability.")

        return worker_bio
