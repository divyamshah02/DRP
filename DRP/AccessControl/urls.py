from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'roles', RoleViewSet, basename='roles-api')
router.register(r'permissions', PermissionViewSet, basename='permissions-api')

urlpatterns = [
    path('', include(router.urls)),
]
