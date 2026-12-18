from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from apps.accounts.models import User


class ERPJWTAuthentication(JWTAuthentication):
    """
    Validates Bearer JWT tokens and attaches cached RBAC roles, permissions,
    and assigned warehouse IDs onto the authenticated Django user.
    """

    def get_user(self, validated_token):
        user_id = validated_token.get('id') or validated_token.get('user_id')
        if not user_id:
            raise exceptions.AuthenticationFailed('Token contained no recognizable user identification')

        try:
            user = (
                User.objects.select_related('employee__department', 'employee__company')
                .prefetch_related(
                    'user_roles__role__role_permissions__permission',
                    'location_access__warehouse',
                    'location_access__site',
                )
                .get(id=user_id)
            )
        except User.DoesNotExist:
            raise exceptions.AuthenticationFailed('Invalid token or user not found')

        if not user.is_active:
            raise exceptions.AuthenticationFailed('Invalid token or inactive user account.')

        roles = []
        perm_set = set()
        for ur in user.user_roles.all():
            roles.append(ur.role.code)
            for rp in ur.role.role_permissions.all():
                if rp.permission and rp.permission.code:
                    perm_set.add(rp.permission.code)

        if 'ADMIN' in roles or user.is_superuser:
            perm_set.add('*')

        user.erp_roles = roles
        user.erp_permissions = sorted(perm_set)
        user.assigned_warehouses = [str(la.warehouse_id) for la in user.location_access.all() if la.warehouse_id]
        return user
