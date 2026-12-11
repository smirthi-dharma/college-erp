"""Bonafide certificates and transfer certificates (docs/CERTIFICATES_ACCEPTANCE.md).

What is printed is frozen when the certificate is issued (C4): `fields` and `text` never follow later changes to the
student. Nothing is deleted: a mistake is cancelled with a reason (C10). Audited (the app is in AUDIT_APPS).
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class CertificateSettings(models.Model):
    """One row per college (pk=1): what the letterhead and signature line say (C13)."""
    affiliation = models.CharField(max_length=200, blank=True, default='', help_text='For example "Affiliated to Anna University, Chennai".')
    address = models.TextField(blank=True, default='', help_text='Empty: the address on fee receipts is used.')
    place = models.CharField(max_length=80, blank=True, default='')
    signatory = models.CharField(max_length=80, default='Principal')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'certificate settings'

    def __str__(self):
        return 'Certificate settings'

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class CertificateCounter(models.Model):
    """The last number used per kind and academic year. Locked while a certificate is numbered (C3)."""
    kind = models.CharField(max_length=10)
    academic_year = models.CharField(max_length=7)  # 2026-27
    last = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['kind', 'academic_year'], name='uniq_certificate_counter')]

    def __str__(self):
        return '%s %s: %s' % (self.kind, self.academic_year, self.last)


class Certificate(models.Model):
    BONAFIDE, TC = 'bonafide', 'tc'
    KINDS = [(BONAFIDE, 'Bonafide certificate'), (TC, 'Transfer certificate')]
    PREFIX = {BONAFIDE: 'BC', TC: 'TC'}
    VALID, CANCELLED = 'valid', 'cancelled'
    STATUSES = [(VALID, 'Valid'), (CANCELLED, 'Cancelled')]

    kind = models.CharField(max_length=10, choices=KINDS)
    academic_year = models.CharField(max_length=7)
    number = models.PositiveIntegerField()
    student = models.ForeignKey('main_app.Student', on_delete=models.PROTECT, related_name='certificates')
    code = models.CharField(max_length=12, unique=True)  # the check code printed on it (C11)
    fields = models.JSONField(default=dict)  # everything printed, frozen at issue
    text = models.TextField()
    issued_on = models.DateField()
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    status = models.CharField(max_length=10, choices=STATUSES, default=VALID)
    cancel_reason = models.CharField(max_length=300, blank=True, default='')
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=['kind', 'academic_year', 'number'], name='uniq_certificate_number'),
            models.UniqueConstraint(fields=['student'], condition=Q(kind='tc', status='valid'), name='one_valid_tc_per_student'),
        ]

    def __str__(self):
        return self.display_number

    @property
    def display_number(self):
        return '%s/%s/%04d' % (self.PREFIX[self.kind], self.academic_year, self.number)

    @property
    def cancelled(self):
        return self.status == self.CANCELLED
