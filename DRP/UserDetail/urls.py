from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'auth', AuthViewSet, basename='auth-api')
router.register(r'logout', LogoutViewSet, basename='logout-api')
router.register(r'me', MeViewSet, basename='me-api')
router.register(r'users', UsersViewSet, basename='users-api')

urlpatterns = [
    path('', include(router.urls)),
]
