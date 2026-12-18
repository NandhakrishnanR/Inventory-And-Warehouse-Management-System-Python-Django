from rest_framework.permissions import BasePermission


def get_user_roles(user):
    if hasattr(user, 'erp_roles'):
        return user.erp_roles
    if hasattr(user, 'get_erp_roles'):
        return user.get_erp_roles()
    return []


def get_user_permissions(user):
    if hasattr(user, 'erp_permissions'):
        return user.erp_permissions
    if hasattr(user, 'get_erp_permissions'):
        return user.get_erp_permissions()
    return []


def require_roles(*allowed_roles):
    class RolePermissionClass(BasePermission):
        message = f"Forbidden. Required role: {' or '.join(allowed_roles)}."

        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            roles = get_user_roles(request.user)
            if 'ADMIN' in roles or request.user.is_superuser:
                return True
            allowed = any(r in allowed_roles for r in roles)
            if not allowed:
                self.message = (
                    f"Forbidden. Required role: {' or '.join(allowed_roles)}. "
                    f"Your active roles: {', '.join(roles)}"
                )
            return allowed

    return RolePermissionClass


def require_permissions(*required_perms):
    class ActionPermissionClass(BasePermission):
        message = f"Forbidden. Missing required permission: {', '.join(required_perms)}."

        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            roles = get_user_roles(request.user)
            perms = get_user_permissions(request.user)
            if 'ADMIN' in roles or '*' in perms or request.user.is_superuser:
                return True
            return all(p in perms for p in required_perms)

    return ActionPermissionClass
