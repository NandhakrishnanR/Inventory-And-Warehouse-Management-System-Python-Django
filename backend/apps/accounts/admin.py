from django.contrib import admin
from .models import Department, Employee, Permission, Role, RolePermission, User, UserLocationAccess, UserRole

admin.site.site_header = 'Enterprise ERP Database Admin'
admin.site.site_title = 'Enterprise ERP Admin'
admin.site.index_title = 'ERP Models & Tables'


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'email', 'is_active', 'is_staff', 'created_at')
    search_fields = ('username', 'email')
    list_filter = ('is_active', 'is_staff')


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'company')
    search_fields = ('code', 'name')


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('employee_code', 'first_name', 'last_name', 'email', 'designation', 'department')
    search_fields = ('employee_code', 'first_name', 'last_name', 'email')


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'is_system')
    search_fields = ('code', 'name')


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'module', 'action')
    list_filter = ('module', 'action')
    search_fields = ('code', 'name')


admin.site.register(UserRole)
admin.site.register(RolePermission)
admin.site.register(UserLocationAccess)
