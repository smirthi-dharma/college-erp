"""Numbers for the daily report and the monthly usage report. One place, so the pages, the CSVs and the tests agree."""
import datetime
from collections import Counter, OrderedDict
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from main_app.models import Attendance

from .models import ABSENCE, FEES, MARKS, DigestMessage, DigestRun, DigestSettings

COLUMNS = OrderedDict([
    ('eligible', 'Guardians to tell'), ('sent', 'Sent'), ('delivered', 'Delivered'), ('read', 'Read'),
    ('failed', 'Failed'), ('unknown', 'Unclear'), ('skipped_no_consent', 'No consent'), ('skipped_no_phone', 'No phone'),
    ('cancelled', 'Cancelled'), ('in_progress', 'In progress'), ('dry_run', 'Dry run'),
])


def daily_counts(day, mode, kind=ABSENCE):
    by_status = Counter(DigestMessage.objects.filter(digest_date=day, mode=mode, kind=kind).values_list('status', flat=True))
    accepted = sum(by_status[s] for s in DigestMessage.ACCEPTED)
    delivered = by_status[DigestMessage.DELIVERED] + by_status[DigestMessage.READ]
    return {
        'eligible': sum(by_status.values()), 'sent': accepted, 'delivered': delivered, 'read': by_status[DigestMessage.READ],
        'failed': by_status[DigestMessage.FAILED], 'unknown': by_status[DigestMessage.UNKNOWN],
        'skipped_no_consent': by_status[DigestMessage.SKIPPED_CONSENT], 'skipped_no_phone': by_status[DigestMessage.SKIPPED_PHONE],
        'cancelled': by_status[DigestMessage.CANCELLED], 'in_progress': by_status[DigestMessage.QUEUED] + by_status[DigestMessage.SENDING],
        'dry_run': by_status[DigestMessage.DRY_RUN],
    }


def late_marked(day):
    """Classes of that day marked after the send time: they were not in the digest (a second message is never sent)."""
    cutoff = timezone.make_aware(datetime.datetime.combine(day, DigestSettings.current().send_time))
    return Attendance.objects.filter(date=day, created_at__gt=cutoff).count()


def day_report(day):
    runs = {(r.kind, r.mode): r for r in DigestRun.objects.filter(date=day)}
    return {
        'day': day, 'counts': daily_counts(day, DigestRun.LIVE), 'dry_counts': daily_counts(day, DigestRun.DRY),
        'live_run': runs.get((ABSENCE, DigestRun.LIVE)), 'dry_run': runs.get((ABSENCE, DigestRun.DRY)), 'late_marked': late_marked(day),
        'fee_counts': daily_counts(day, DigestRun.LIVE, FEES), 'fee_dry_counts': daily_counts(day, DigestRun.DRY, FEES),
        'fee_live_run': runs.get((FEES, DigestRun.LIVE)), 'fee_dry_run': runs.get((FEES, DigestRun.DRY)),
        'marks_counts': daily_counts(day, DigestRun.LIVE, MARKS), 'marks_dry_counts': daily_counts(day, DigestRun.DRY, MARKS),
        'marks_live_run': runs.get((MARKS, DigestRun.LIVE)), 'marks_dry_run': runs.get((MARKS, DigestRun.DRY)),
        'messages': DigestMessage.objects.filter(digest_date=day).select_related('guardian').order_by('kind', 'mode', 'status', 'id'),
    }


def month_usage(year, month):
    """Live messages Meta accepted in a month, per category: count and estimated cost."""
    rows = (DigestMessage.objects.filter(mode=DigestRun.LIVE, status__in=DigestMessage.ACCEPTED,
                                         digest_date__year=year, digest_date__month=month)
            .values('category').annotate(count=Count('id'), cost=Sum('billed_rate')).order_by('category'))
    result = [{'category': r['category'] or 'unknown', 'count': r['count'], 'cost': r['cost'] or Decimal('0')} for r in rows]
    return {'rows': result, 'total_count': sum(r['count'] for r in result), 'total_cost': sum((r['cost'] for r in result), Decimal('0'))}
