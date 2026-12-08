"""One row per invitation e-mail (docs/INVITATIONS_ACCEPTANCE.md, V6). Itself a log, so not audited row by row: each batch
is one audit entry. The link and its token are never stored."""
from django.db import models
from django.utils import timezone


class Invitation(models.Model):
    SENT, FAILED = 'sent', 'failed'
    STATUSES = [(SENT, 'Sent'), (FAILED, 'Failed')]

    user = models.ForeignKey('main_app.CustomUser', on_delete=models.CASCADE, related_name='invitations')
    sent_at = models.DateTimeField(default=timezone.now, db_index=True)
    sent_by_email = models.CharField(max_length=254)
    status = models.CharField(max_length=6, choices=STATUSES)
    error = models.CharField(max_length=300, blank=True, default='')

    audit_exempt = True

    class Meta:
        ordering = ['-sent_at', '-pk']

    def __str__(self):
        return 'Invitation #%s (%s)' % (self.pk, self.status)
