from django.urls import path
from apps.accounts.views import (
    AssignRoleView,
    LoginView,
    LogoutView,
    MeView,
    PermissionListView,
    RemoveRoleView,
    RoleListView,
    ToggleUserStatusView,
    UserListView,
)

urlpatterns = [
    path('login', LoginView.as_view(), name='auth-login'),
    path('logout', LogoutView.as_view(), name='auth-logout'),
    path('me', MeView.as_view(), name='auth-me'),
    path('users', UserListView.as_view(), name='auth-users'),
    path('roles', RoleListView.as_view(), name='auth-roles'),
    path('permissions', PermissionListView.as_view(), name='auth-permissions'),
    path('users/<uuid:user_id>/assign-role', AssignRoleView.as_view(), name='auth-assign-role'),
    path('users/<uuid:user_id>/roles/<uuid:role_id>', RemoveRoleView.as_view(), name='auth-remove-role'),
    path('users/<uuid:user_id>/toggle-status', ToggleUserStatusView.as_view(), name='auth-toggle-status'),
]
