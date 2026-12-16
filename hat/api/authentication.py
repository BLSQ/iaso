from rest_framework import permissions
from rest_framework.authentication import SessionAuthentication


class CsrfExemptSessionAuthentication(SessionAuthentication):
    def enforce_csrf(self, request):
        return  # To not perform the csrf check previously happening


class UserAccessPermission(permissions.BasePermission):
    def has_permission(self, request, view):  # type: ignore
        user = request.user
        access_granted = False
        if hasattr(view, "permission_required"):
            for permission in view.permission_required:
                # Pass the full permission name because views list permission objects, while Django's has_perm only
                # understands "app_label.codename" strings and silently returns False for anything else.
                if user.has_perm(permission.full_name()):
                    access_granted = True
        else:
            access_granted = True
        if access_granted:
            return user and user.is_authenticated
        return False
