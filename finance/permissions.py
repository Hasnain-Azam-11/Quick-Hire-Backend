from django.core.exceptions import ObjectDoesNotExist
from rest_framework import permissions


class IsPaymentClient(permissions.BasePermission):
    """Allows access only to the Client who owns the Payment's ServiceRequest."""

    message = "Only the client for this service request can perform this action."

    def has_object_permission(self, request, view, obj):
        return obj.service_request.client.user_id == request.user.id


class IsPaymentWorker(permissions.BasePermission):
    """Allows access only to the Worker assigned to the Payment's ServiceRequest."""

    message = "Only the assigned worker for this service request can perform this action."

    def has_object_permission(self, request, view, obj):
        worker = obj.service_request.assigned_worker
        return worker is not None and worker.client_profile.user_id == request.user.id


class IsPaymentParty(permissions.BasePermission):
    """Allows access only to the Client or assigned Worker of the Payment's ServiceRequest."""

    message = "Only the client or assigned worker for this service request can perform this action."

    def has_object_permission(self, request, view, obj):
        user_id = request.user.id
        if obj.service_request.client.user_id == user_id:
            return True
        worker = obj.service_request.assigned_worker
        return worker is not None and worker.client_profile.user_id == user_id


class IsWorkerUser(permissions.BasePermission):
    """Allows access only to authenticated users who have a WorkerBio profile."""

    message = "Only registered workers can access this endpoint."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        try:
            _ = user.client_profile.worker_bio
            return True
        except ObjectDoesNotExist:
            return False
