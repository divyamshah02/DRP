from django.contrib import admin
from django.conf import settings
from django.urls import path, include
from django.conf.urls.static import static

# Page URLs come from FrontEnd only. Every other app is mounted as "<app>-api/"
# and returns JSON. Each module registers its own line below as it is built.
urlpatterns = [
    path('admin/', admin.site.urls),

    path('', include('FrontEnd.urls')),
    path('user-api/', include('UserDetail.urls')),
    path('org-api/', include('Organization.urls')),
    path('access-api/', include('AccessControl.urls')),
    path('inventory-api/', include('Inventory.urls')),
    path('procurement-api/', include('Procurement.urls')),
    path('sales-api/', include('Sales.urls')),
    path('finance-api/', include('Finance.urls')),
    path('hr-api/', include('HR.urls')),
    path('production-api/', include('Production.urls')),
    path('core-api/', include('Core.urls')),
    path('platform-api/', include('PlatformAdmin.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
