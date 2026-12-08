"""The college admin's setup checklist (docs/ONBOARDING_ACCEPTANCE.md, N6): each step is ticked from the data, never by hand."""
from dataclasses import dataclass

from django.urls import reverse


@dataclass
class Step:
    title: str
    detail: str
    url: str
    done: bool
    required: bool = True


def steps():
    from academics.models import Programme, Section, Subject, SubjectOffering
    from attendance.models import AttendanceRule
    from fees import razorpay
    from fees.models import FeeStructure
    from invitations.models import Invitation
    from main_app.models import CustomUser, Staff, Student
    from messaging.models import DigestSettings
    from obe.models import CourseOutcome
    from privacy.models import PrivacySettings
    return [
        Step('Departments and programmes', 'Add each department and the programmes it runs.', reverse('academics_home'),
             Programme.objects.exists()),
        Step('Regulations, batches and sections', 'For each programme: its regulation, the admission batches and sections.',
             reverse('academics_home'), Section.objects.exists()),
        Step('Subjects', 'The subjects of each semester, under their regulation.', reverse('academics_home'), Subject.objects.exists()),
        Step('Staff', 'Import teachers from Excel (or add them one by one).', reverse('import_home'), Staff.objects.exists()),
        Step('Students and parents', 'Import students and their parents from Excel.', reverse('import_home'), Student.objects.exists()),
        Step('Term and classes', 'Create the academic term and the subject offerings (subject, section, teacher).',
             reverse('academics_home'), SubjectOffering.objects.exists()),
        Step('Fee structure', 'Fee heads and a structure for each batch; then charge it.', reverse('fees_structures'),
             FeeStructure.objects.exists()),
        Step('Attendance rule', 'Check the 75% rule for each regulation (the defaults apply until you save one).',
             reverse('rules_list'), AttendanceRule.objects.exists(), required=False),
        Step('Accounts staff', 'Give the fees counter its own login.', reverse('fees_users'),
             CustomUser.objects.filter(user_type=CustomUser.ACCOUNTS).exists(), required=False),
        Step('Principal login', 'A read-only login for the principal or management.', reverse('management_users'),
             CustomUser.objects.filter(user_type=CustomUser.MANAGEMENT).exists(), required=False),
        Step('Online fee payment', "Connect the college's own Razorpay account.", reverse('fees_keys'), razorpay.configured(),
             required=False),
        Step('WhatsApp to parents', 'Turn on the daily absence message (try a dry run first).', reverse('messaging_settings'),
             DigestSettings.objects.filter(enabled=True).exists(), required=False),
        Step('Login invitations', 'E-mail imported staff and students a link to choose their password.', reverse('invitations_home'),
             Invitation.objects.exists(), required=False),
        Step('Privacy contact', 'Name the grievance officer shown on the privacy notice (DPDP Act).', reverse('privacy_settings'),
             PrivacySettings.objects.exclude(officer_name='').exists(), required=False),
        Step('Course outcomes', 'COs and the CO-PO map for each subject, for accreditation.', reverse('obe_home'),
             CourseOutcome.objects.exists(), required=False),
    ]


def progress():
    """(required steps done, required steps) for the banner on the admin home page: one query, whatever the college's size."""
    from django.contrib.contenttypes.models import ContentType
    from django.db.models import Exists

    from academics.models import Programme, Section, Subject, SubjectOffering
    from fees.models import FeeStructure
    from main_app.models import Staff, Student
    models = (Programme, Section, Subject, Staff, Student, SubjectOffering, FeeStructure)  # the required steps, as in steps()
    # ContentType always has rows: it carries the EXISTS checks so all of them go in one query
    row = (ContentType.objects.annotate(**{'s%d' % i: Exists(m.objects.all()) for i, m in enumerate(models)})
           .values_list(*('s%d' % i for i in range(len(models))))[:1])
    values = next(iter(row), (False,) * len(models))
    return sum(bool(v) for v in values), len(models)
