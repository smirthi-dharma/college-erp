"""DPDP Act: the college's privacy contact, data-subject requests and erasures (docs/DPDP_ACCEPTANCE.md)."""
import datetime

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class PrivacySettings(models.Model):
    """One row per college (pk 1): the grievance officer shown on the public notice, and the answer time."""
    officer_name = models.CharField('Grievance officer', max_length=150, blank=True, default='')
    officer_email = models.EmailField('Their e-mail', blank=True, default='')
    officer_phone = models.CharField('Their phone', max_length=20, blank=True, default='')
    response_days = models.PositiveSmallIntegerField(
        'Days to answer a request', default=30, validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text='Counted from the day the request is received (the DPDP Rules allow at most 90).')
    notice_extra = models.TextField('Anything to add to the privacy notice', blank=True, default='', max_length=3000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'privacy settings'

    def __str__(self):
        return 'Privacy settings'

    @classmethod
    def current(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


class DataRequest(models.Model):
    ACCESS, CORRECTION, ERASURE, GRIEVANCE = 'access', 'correction', 'erasure', 'grievance'
    KINDS = [(ACCESS, 'Copy of my data'), (CORRECTION, 'Correct my data'), (ERASURE, 'Erase my data'),
             (GRIEVANCE, 'Grievance')]
    SELF, PARENT, GUARDIAN, OTHER = 'self', 'parent', 'guardian', 'other'
    RELATIONS = [(SELF, 'The student'), (PARENT, 'Parent'), (GUARDIAN, 'Guardian'), (OTHER, 'Someone else')]
    PORTAL, EMAIL, PAPER, IN_PERSON, PHONE = 'portal', 'email', 'paper', 'in_person', 'phone'
    CHANNELS = [(PORTAL, "Student's own page"), (EMAIL, 'E-mail'), (PAPER, 'Letter / form'), (IN_PERSON, 'In person'),
                (PHONE, 'Phone')]
    RECEIVED, IN_PROGRESS, COMPLETED, REFUSED = 'received', 'in_progress', 'completed', 'refused'
    STATUSES = [(RECEIVED, 'Received'), (IN_PROGRESS, 'In progress'), (COMPLETED, 'Completed'), (REFUSED, 'Refused')]
    OPEN = (RECEIVED, IN_PROGRESS)

    student = models.ForeignKey('main_app.Student', null=True, blank=True, on_delete=models.PROTECT, related_name='data_requests',
                                help_text='Whose data the request is about (empty for a general grievance).')
    kind = models.CharField(max_length=12, choices=KINDS)
    requester_name = models.CharField('Requested by', max_length=150)
    relation = models.CharField(max_length=10, choices=RELATIONS, default=SELF)
    channel = models.CharField(max_length=10, choices=CHANNELS)
    request_text = models.TextField('What they asked for', max_length=3000)
    received_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    status = models.CharField(max_length=12, choices=STATUSES, default=RECEIVED, db_index=True)
    resolution = models.TextField('Answer / note', blank=True, default='', max_length=3000)
    created_by = models.ForeignKey('main_app.CustomUser', null=True, on_delete=models.SET_NULL, related_name='+')
    handled_by = models.ForeignKey('main_app.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-received_on', '-pk']

    def __str__(self):
        return 'Request #%s (%s)' % (self.pk, self.kind)

    def save(self, *args, **kwargs):
        if not self.due_on:
            self.due_on = self.received_on + datetime.timedelta(days=PrivacySettings.current().response_days)
        super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def overdue(self):
        return self.is_open and self.due_on < timezone.localdate()


class Erasure(models.Model):
    """One per erased student: proof that it was done, when and by whom, and what was changed (counts, no personal data)."""
    student = models.OneToOneField('main_app.Student', on_delete=models.PROTECT, related_name='erasure')
    request = models.ForeignKey(DataRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    erased_by_email = models.CharField(max_length=254)
    erased_at = models.DateTimeField(default=timezone.now)
    summary = models.JSONField(default=dict)

    def __str__(self):
        return 'Erasure of student #%s' % self.student_id
