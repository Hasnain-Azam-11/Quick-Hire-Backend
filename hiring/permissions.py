from django.core.exceptions import ObjectDoesNotExist
from rest_framework import permissions


class IsRequestParty(permissions.BasePermission):
    """Allows access only to the request's owning Client or assigned Worker."""

    def has_object_permission(self, request, view, obj):
        user = request.user
        if obj.client.user_id == user.id:
            return True
        if obj.assigned_worker and obj.assigned_worker.client_profile.user_id == user.id:
            return True
        return False


class IsRequestClient(permissions.BasePermission):
    """Allows access only to the Client who owns the ServiceRequest."""

    def has_object_permission(self, request, view, obj):
        return obj.client.user_id == request.user.id


class IsVerifiedFreelancer(permissions.BasePermission):
    """Allows access only to approved, verified Freelancer workers."""

    message = "Only approved, verified freelancers can access open bidding requests."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        try:
            worker_bio = user.client_profile.worker_bio
        except ObjectDoesNotExist:
            return False
        return (
            worker_bio.worker_type == 'freelancer'
            and worker_bio.verification_status == 'approved'
            and worker_bio.is_verified is True
        )


class IsAssignedWorker(permissions.BasePermission):
    """Allows access only to the Worker currently assigned to the ServiceRequest."""

    message = "Only the assigned worker can perform this action."

    def has_object_permission(self, request, view, obj):
        return (
            obj.assigned_worker is not None
            and obj.assigned_worker.client_profile.user_id == request.user.id
        )
