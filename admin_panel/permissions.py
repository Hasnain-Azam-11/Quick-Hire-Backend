from rest_framework import permissions

GROUP_SUPER_ADMIN = 'Super Admin'
GROUP_DISPATCHER = 'Dispatcher'
GROUP_FINANCE = 'Finance'


def _has_admin_group(user, allowed_groups):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return user.is_staff and user.groups.filter(name__in=allowed_groups).exists()


class IsSuperAdmin(permissions.BasePermission):
    """Allows access only to Superusers or staff members in the 'Super Admin' group."""

    message = "Super Admin privileges are required."

    def has_permission(self, request, view):
        return _has_admin_group(request.user, [GROUP_SUPER_ADMIN])


class IsDispatcher(permissions.BasePermission):
    """Allows access to staff in 'Dispatcher' or 'Super Admin' (and Superusers)."""

    message = "Dispatcher or Super Admin privileges are required."

    def has_permission(self, request, view):
        return _has_admin_group(request.user, [GROUP_DISPATCHER, GROUP_SUPER_ADMIN])


class IsFinanceAdmin(permissions.BasePermission):
    """Allows access to staff in 'Finance' or 'Super Admin' (and Superusers)."""

    message = "Finance Admin or Super Admin privileges are required."

    def has_permission(self, request, view):
        return _has_admin_group(request.user, [GROUP_FINANCE, GROUP_SUPER_ADMIN])
