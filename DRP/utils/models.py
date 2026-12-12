from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantManager(models.Manager):
    def for_organization(self, organization):
        """Every tenant query must start here (or filter by organization explicitly)."""
        return self.filter(organization=organization)


class TenantModel(TimeStampedModel):
    """Base for every record that belongs to one organization.

    PROTECT keeps customer data safe: an organization with records can never be
    deleted by accident, only deactivated."""
    organization = models.ForeignKey(
        'Organization.Organization',
        on_delete=models.PROTECT,
        related_name='%(app_label)s_%(class)s_set',
    )

    objects = TenantManager()

    class Meta:
        abstract = True
