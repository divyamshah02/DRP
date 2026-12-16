from django.contrib import admin

from .models import PriceBundle, PriceItem, PricingSettings

# Customers, subscriptions and module switches live in Organization/admin.py. This file holds the price list.


@admin.register(PriceItem)
class PriceItemAdmin(admin.ModelAdmin):
    list_display = ('name', 'key', 'price', 'is_core', 'requires', 'sort_order')
    search_fields = ('name', 'key')


@admin.register(PriceBundle)
class PriceBundleAdmin(admin.ModelAdmin):
    list_display = ('name', 'tag', 'price', 'highlight', 'sort_order')


@admin.register(PricingSettings)
class PricingSettingsAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'gst_percent', 'amc_percent', 'amc_minimum', 'shared_hosting_monthly', 'private_hosting_monthly')
