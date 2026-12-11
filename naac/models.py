"""Figures the ERP does not hold, typed per academic year by the college admin (docs/NAAC_ACCEPTANCE.md, N7).

A missing row means "not entered", never 0. Changes are audited (the app is in AUDIT_APPS).
"""
from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models

MAX_FIGURE = 100_000


class YearFigure(models.Model):
    SANCTIONED_SEATS, SANCTIONED_POSTS, PHD_TEACHERS, TEACHING_YEARS = 'sanctioned_seats', 'sanctioned_posts', 'phd_teachers', 'teaching_years'
    CODES = [
        (SANCTIONED_SEATS, 'Sanctioned seats for students admitted this year (2.1.1)'),
        (SANCTIONED_POSTS, 'Sanctioned full-time teaching posts (2.4.1)'),
        (PHD_TEACHERS, 'Full-time teachers with a PhD or equal (2.4.2)'),
        (TEACHING_YEARS, 'Total years full-time teachers have taught in this college (2.4.3)'),
    ]

    year = models.PositiveSmallIntegerField()  # first calendar year of the academic year: 2025 = 2025-26
    code = models.CharField(max_length=20, choices=CODES)
    value = models.PositiveIntegerField(validators=[MaxValueValidator(MAX_FIGURE)])
    note = models.CharField(max_length=200, blank=True, default='')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-year', 'code']
        constraints = [models.UniqueConstraint(fields=['year', 'code'], name='uniq_naac_figure_per_year')]

    def __str__(self):
        return '%s %s-%02d' % (self.get_code_display(), self.year, (self.year + 1) % 100)
