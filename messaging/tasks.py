"""Background jobs. All logic lives in services.py; these only pick the college and call it.

Run with:  celery -A college_management_system worker -B -l info     (needs Redis: REDIS_URL)
Without Redis (a cron job works too):  manage.py run_digest
"""
import logging

from celery import shared_task
from django_tenants.utils import tenant_context

from colleges.models import College

from . import retention, services

logger = logging.getLogger(__name__)


def _college(schema):
    return College.objects.get(schema_name=schema)


@shared_task(name='messaging.tasks.send_message_task')
def send_message_task(schema, message_id):
    with tenant_context(_college(schema)):
        action, delay = services.send_message(message_id)
    if action == 'retry':  # a transient failure: try again later (the message row says how many attempts were made)
        send_message_task.apply_async(args=[schema, message_id], countdown=delay)
    return action


@shared_task(name='messaging.tasks.dispatch_due_digests')
def dispatch_due_digests():
    """Every minute: for each college, start today's run if it is due, queue its messages, tidy up stuck ones."""
    queued = 0
    for college in College.objects.filter(is_active=True).exclude(schema_name='public'):
        try:
            with tenant_context(college):
                _, ids = services.start_run()
                _, fee_ids = services.start_run(kind=services.FEES)
                _, marks_ids = services.start_run(kind=services.MARKS)
                ids = list(ids) + list(fee_ids) + list(marks_ids) + services.sweep()
            for message_id in ids:
                send_message_task.delay(college.schema_name, message_id)
                queued += 1
        except Exception:  # one college's problem must not stop the others
            logger.exception('Digest dispatch failed for %s', college.schema_name)
    return queued


@shared_task(name='messaging.tasks.purge_old_messages')
def purge_old_messages():
    """Nightly: delete each college's message rows older than its retention."""
    removed = 0
    for college in College.objects.filter(is_active=True).exclude(schema_name='public'):
        try:
            with tenant_context(college):
                removed += retention.purge()[0]
        except Exception:  # one college's problem must not stop the others
            logger.exception('Message purge failed for %s', college.schema_name)
    return removed
