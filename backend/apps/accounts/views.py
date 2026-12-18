from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from config.responses import error_response, success_response
from apps.accounts.models import Permission, Role, User, UserRole
from apps.accounts.permissions import require_roles
from apps.reports.tasks import log_audit


def _serialize_user_profile(user):
    roles = user.get_erp_roles()
    permissions = user.get_erp_permissions()
    emp = getattr(user, 'employee', None)
    warehouses = []
    for la in user.location_access.select_related('warehouse').all():
        warehouses.append({
            'id': str(la.warehouse_id) if la.warehouse_id else None,
            'code': la.warehouse.code if la.warehouse else None,
            'name': la.warehouse.name if la.warehouse else None,
            'accessLevel': la.access_level,
        })

    return {
        'id': str(user.id),
        'username': user.username,
        'email': user.email,
        'employee': {
            'code': emp.employee_code,
            'name': f'{emp.first_name} {emp.last_name}',
            'designation': emp.designation,
            'department': emp.department.name if emp.department else None,
            'company': emp.company.name if emp.company else None,
        } if emp else None,
        'roles': roles,
        'permissions': permissions,
        'warehouses': warehouses,
    }


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username_or_email = (request.data.get('usernameOrEmail') or request.data.get('username') or '').strip()
        password = request.data.get('password') or ''

        if not username_or_email or not password:
            return error_response('Username or Email and password are required', status.HTTP_400_BAD_REQUEST)

        user = (
            User.objects.select_related('employee__department', 'employee__company')
            .prefetch_related('user_roles__role__role_permissions__permission', 'location_access__warehouse')
            .filter(Q(username=username_or_email) | Q(email=username_or_email))
            .first()
        )

        if not user or not user.check_password(password):
            return error_response('Invalid credentials', status.HTTP_401_UNAUTHORIZED)

        if not user.is_active:
            return error_response('User account is deactivated. Contact administrator.', status.HTTP_403_FORBIDDEN)

        token = AccessToken.for_user(user)
        token['username'] = user.username
        token['email'] = user.email
        token['roles'] = user.get_erp_roles()

        log_audit(
            actor_id=str(user.id),
            action='LOGIN',
            entity='User',
            entity_id=str(user.id),
            reference=user.username,
            ip_address=request.META.get('REMOTE_ADDR'),
            user_agent=request.META.get('HTTP_USER_AGENT'),
        )

        return success_response(
            data={'token': str(token), 'user': _serialize_user_profile(user)},
            message='Login successful',
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        log_audit(
            actor_id=str(request.user.id),
            action='LOGOUT',
            entity='User',
            entity_id=str(request.user.id),
            reference=request.user.username,
        )
        return success_response(message='Successfully logged out')


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = (
            User.objects.select_related('employee__department', 'employee__company')
            .prefetch_related('user_roles__role__role_permissions__permission', 'location_access__warehouse')
            .get(id=request.user.id)
        )
        return success_response(data=_serialize_user_profile(user))


class UserListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        users = (
            User.objects.select_related('employee__department')
            .prefetch_related('user_roles__role__role_permissions__permission', 'location_access__warehouse')
            .order_by('username')
        )
        data = []
        for u in users:
            emp = getattr(u, 'employee', None)
            data.append({
                'id': str(u.id),
                'username': u.username,
                'email': u.email,
                'name': f'{emp.first_name} {emp.last_name}' if emp else u.username,
                'designation': emp.designation if emp else 'Staff',
                'department': emp.department.name if emp and emp.department else 'General Operations',
                'roles': u.get_erp_roles(),
                'permissions': u.get_erp_permissions(),
                'warehouses': [
                    {
                        'id': str(la.warehouse_id) if la.warehouse_id else None,
                        'code': la.warehouse.code if la.warehouse else None,
                        'name': la.warehouse.name if la.warehouse else None,
                        'accessLevel': la.access_level,
                    }
                    for la in u.location_access.all()
                ],
                'isActive': u.is_active,
                'createdAt': u.created_at.isoformat(),
            })
        return success_response(data=data)


class RoleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        roles = Role.objects.prefetch_related('role_permissions__permission', 'user_roles').order_by('code')
        data = []
        for r in roles:
            data.append({
                'id': str(r.id),
                'code': r.code,
                'name': r.name,
                'description': r.description,
                'userCount': r.user_roles.count(),
                'permissions': [
                    {
                        'id': str(rp.permission.id),
                        'code': rp.permission.code,
                        'name': rp.permission.name,
                        'module': rp.permission.module,
                    }
                    for rp in r.role_permissions.all()
                ],
            })
        return success_response(data=data)


class PermissionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        perms = Permission.objects.order_by('module', 'code')
        data = [
            {
                'id': str(p.id),
                'code': p.code,
                'name': p.name,
                'module': p.module,
                'action': p.action,
                'description': p.description,
            }
            for p in perms
        ]
        return success_response(data=data)


class AssignRoleView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def post(self, request, user_id):
        role_id = request.data.get('roleId')
        if not role_id:
            return error_response('roleId is required', status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(id=user_id).first()
        if not user:
            return error_response('User not found', status.HTTP_404_NOT_FOUND)

        role = Role.objects.filter(id=role_id).first()
        if not role:
            return error_response('Role not found', status.HTTP_404_NOT_FOUND)

        if UserRole.objects.filter(user=user, role=role).exists():
            return error_response('User already has this role', status.HTTP_400_BAD_REQUEST)

        UserRole.objects.create(user=user, role=role)
        log_audit(
            actor_id=str(request.user.id),
            action='ASSIGN_ROLE',
            entity='UserRole',
            entity_id=str(user.id),
            reference=f'{user.username} -> {role.code}',
        )
        return success_response(message=f'Role {role.code} successfully assigned to {user.username}')


class RemoveRoleView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def delete(self, request, user_id, role_id):
        UserRole.objects.filter(user_id=user_id, role_id=role_id).delete()
        log_audit(
            actor_id=str(request.user.id),
            action='REVOKE_ROLE',
            entity='UserRole',
            entity_id=str(user_id),
            reference=f'Revoked role {role_id} from {user_id}',
        )
        return success_response(message='Role revoked successfully')


class ToggleUserStatusView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, user_id):
        user = User.objects.filter(id=user_id).first()
        if not user:
            return error_response('User not found', status.HTTP_404_NOT_FOUND)

        prev = user.is_active
        user.is_active = not prev
        user.save(update_fields=['is_active', 'updated_at'])

        log_audit(
            actor_id=str(request.user.id),
            action='UPDATE_STATUS',
            entity='User',
            entity_id=str(user.id),
            reference=user.username,
            before_value={'isActive': prev},
            after_value={'isActive': user.is_active},
        )
        return success_response(
            message=f"User account {'activated' if user.is_active else 'deactivated'}",
            data={'id': str(user.id), 'username': user.username, 'isActive': user.is_active},
        )
