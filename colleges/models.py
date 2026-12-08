from django.db import models
from django_tenants.models import DomainMixin, TenantMixin


class College(TenantMixin):
    """One row per college. Each college's data lives in its own PostgreSQL schema."""

    name = models.CharField(max_length=200)
    created_on = models.DateField(auto_now_add=True)
    is_active = models.BooleanField(default=True)  # False = paused: every page of the college answers 503 (webhooks still work)
    paused_reason = models.CharField(max_length=300, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)
    onboarded_by = models.CharField(max_length=254, blank=True)  # the platform admin's e-mail
    # The subscription (docs/INVITATIONS_ACCEPTANCE.md, V7): set by our platform admin only.
    PILOT, ANNUAL = 'pilot', 'annual'
    PLANS = [(PILOT, 'Pilot'), (ANNUAL, 'Annual')]
    plan = models.CharField(max_length=10, choices=PLANS, default=PILOT)
    student_cap = models.PositiveIntegerField(null=True, blank=True)  # active students allowed; empty = no cap

    def students_left(self, active_students):
        """How many more students may be added (None = no cap)."""
        return None if self.student_cap is None else max(0, self.student_cap - active_students)

    # Create the schema (and run tenant migrations) when the row is first saved.
    auto_create_schema = True
    # Deleting a College row must never silently drop the college's data;
    # tests and ops tooling call delete(force_drop=True) explicitly.
    auto_drop_schema = False

    def __str__(self):
        return self.name


class Domain(DomainMixin):
    """Subdomain(s) that route to a college, e.g. demo.ourerp.in."""


class MessageRoute(models.Model):
    """Which college a WhatsApp message id belongs to.

    Meta calls ONE webhook URL for every college, and its delivery reports carry only the message id, so this public
    table maps an id back to the college that sent it. It holds no message text and no phone number.
    """
    wamid = models.CharField(max_length=200, unique=True)
    college = models.ForeignKey(College, on_delete=models.CASCADE, related_name='message_routes')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return 'Message route #%s' % self.pk
