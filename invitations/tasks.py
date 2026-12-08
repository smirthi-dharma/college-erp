from celery import shared_task
from django_tenants.utils import tenant_context

from colleges.models import College


@shared_task(name='invitations.tasks.send_invitations')
def send_invitations(schema, user_ids, sent_by_email, base_url):
    from . import services
    with tenant_context(College.objects.get(schema_name=schema)):
        return services.send_to(user_ids, sent_by_email, base_url)
