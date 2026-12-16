from django.db import models

from utils.models import TimeStampedModel


class PriceItem(TimeStampedModel):
    """The list price of the Core platform or one module. Edited by DRP platform administrators."""

    key = models.SlugField(max_length=50, unique=True, help_text='Matches the module key, for example "inventory". "core" is the mandatory platform.')
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text='One-time license, before GST.')
    is_core = models.BooleanField(default=False, help_text='Every customer needs the core platform.')
    requires = models.CharField(max_length=200, blank=True, help_text='Comma-separated keys that must be bought with this one.')
    sort_order = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ['sort_order', 'key']

    def required_keys(self):
        return [k.strip() for k in self.requires.split(',') if k.strip()]

    def __str__(self):
        return self.name


class PriceBundle(TimeStampedModel):
    """A ready-made group of licenses sold at one price."""

    name = models.CharField(max_length=100, unique=True)
    tag = models.CharField(max_length=30, blank=True, help_text='A short badge such as "Popular".')
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text='One-time license for everything in the bundle, before GST.')
    includes = models.JSONField(default=list, help_text='Price item keys in this bundle. Always contains "core".')
    highlight = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ['sort_order', 'price', 'pk']

    def __str__(self):
        return self.name


class PricingSettings(TimeStampedModel):
    """Taxes, maintenance and hosting terms that go with the list prices. There is only ever one row."""

    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    amc_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18, help_text='Yearly maintenance as a percentage of the license value.')
    amc_minimum = models.DecimalField(max_digits=12, decimal_places=2, default=6000, help_text='The least a customer pays for maintenance in a year.')
    amc_included_months = models.PositiveIntegerField(default=12, help_text='Months of maintenance included with the license.')
    shared_hosting_monthly = models.DecimalField(max_digits=12, decimal_places=2, default=1200)
    private_hosting_monthly = models.DecimalField(max_digits=12, decimal_places=2, default=1900)
    trial_days = models.PositiveIntegerField(default=14)
    currency_symbol = models.CharField(max_length=5, default='₹')

    class Meta:
        verbose_name_plural = 'pricing settings'

    def __str__(self):
        return 'Pricing settings'
