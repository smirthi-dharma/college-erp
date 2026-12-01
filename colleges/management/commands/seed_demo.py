"""Fill a DEMO college with sample data so every role has something to look at.

For development and demo tenants only: the schema name must start with "demo". Safe to re-run: every row is looked up
before it is created and nothing that already exists is changed (so edits made through the app survive a re-run).
All phone numbers are obviously fake (+91 90000 000xx); no real person's data is used.
"""
import datetime
import decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import tenant_context

from colleges.models import College

DEMO_PREFIX = 'demo'

# (first, last, guardian index); students 1 and 2 are siblings and share guardian 0.
STUDENTS = [
    ('Aarthi', 'Kumar', 0), ('Arjun', 'Kumar', 0), ('Divya', 'Raman', 1), ('Karthik', 'Subramanian', 2),
    ('Meena', 'Iyer', 3), ('Nithya', 'Pillai', 4), ('Pranav', 'Nair', 5), ('Priya', 'Selvam', 6),
    ('Rahul', 'Venkat', 7), ('Sneha', 'Mohan', 8),
]
# (name, relation, consent): a mix, so the consent alerts and the WhatsApp consent guard have something to act on.
GUARDIANS = [
    ('Mr. Kumar', 'father', 'yes'), ('Mrs. Raman', 'mother', 'yes'), ('Mr. Subramanian', 'father', 'unknown'),
    ('Mrs. Iyer', 'mother', 'yes'), ('Mr. Pillai', 'father', 'no'), ('Mrs. Nair', 'mother', 'yes'),
    ('Mr. Selvam', 'father', 'unknown'), ('Mrs. Venkat', 'mother', 'yes'), ('Mr. Mohan', 'father', 'yes'),
]
SUBJECTS = [('CS101', 'Programming in Python', 1, 4), ('MA101', 'Engineering Mathematics I', 2, 4)]  # code, name, period, credits


def weekdays_before(today, count):
    days, day = [], today
    while len(days) < count:
        day -= datetime.timedelta(days=1)
        if day.weekday() < 5:
            days.append(day)
    return sorted(days)


class Command(BaseCommand):
    help = 'Add a sample programme, section, subjects, 10 students with guardians and 10 days of attendance to a demo college.'

    def add_arguments(self, parser):
        parser.add_argument('--schema', default='demo', help='Must start with "demo".')
        parser.add_argument('--password', default='demo-pass-123', help='Dev password for the demo users that get created.')

    def handle(self, *args, **opts):
        schema = opts['schema']
        if not schema.startswith(DEMO_PREFIX):
            raise CommandError('Refusing to seed "%s": only demo colleges (schema name starting with "%s") may be seeded.'
                               % (schema, DEMO_PREFIX))
        college = College.objects.filter(schema_name=schema).first()
        if college is None:
            raise CommandError('No college with schema "%s". Run create_demo_college first.' % schema)
        with tenant_context(college), transaction.atomic():
            counts = self.seed(schema, opts['password'])
        self.stdout.write(self.style.SUCCESS('Seeded "%s": %s' % (schema, ', '.join('%s %s' % (v, k) for k, v in counts.items()))))

    def seed(self, schema, password):
        from academics.models import (
            AcademicTerm,
            Batch,
            Department,
            Programme,
            Regulation,
            Section,
            Subject,
            SubjectOffering,
        )
        from academics.services import enrol_section_in_core
        from attendance import services as attendance
        from main_app.consent import record_consent
        from main_app.models import Attendance, ConsentRecord, CustomUser, Guardian, Staff, Student, StudentGuardian

        counts = {}

        def get(model, lookup, defaults=None):
            obj, created = model.objects.get_or_create(defaults=defaults or {}, **lookup)
            counts[model.__name__] = counts.get(model.__name__, 0) + created
            return obj

        def user(email, user_type, first, last):
            existing = CustomUser.objects.filter(email=email).first()
            if existing:
                return existing
            counts['users'] = counts.get('users', 0) + 1
            return CustomUser.objects.create_user(email, password, first_name=first, last_name=last, user_type=user_type)

        today = datetime.date.today()
        dept = get(Department, {'code': 'CSE'}, {'name': 'Computer Science and Engineering'})
        prog = get(Programme, {'code': 'BTCSE'}, {'department': dept, 'name': 'B.Tech Computer Science', 'duration_semesters': 8})
        reg = get(Regulation, {'programme': prog, 'name': 'R2026'}, {'effective_from': datetime.date(2026, 6, 1)})
        batch = get(Batch, {'programme': prog, 'start_year': today.year}, {'regulation': reg})
        section = get(Section, {'batch': batch, 'name': 'A'})
        term = get(AcademicTerm, {'name': 'Demo term (current)'},
                   {'start_date': today - datetime.timedelta(days=35), 'end_date': today + datetime.timedelta(days=120)})

        user('admin@%s.in' % schema, CustomUser.COLLEGE_ADMIN, 'Demo', 'Admin')
        user('principal@%s.in' % schema, CustomUser.MANAGEMENT, 'Demo', 'Principal')  # read-only: dashboard, Student 360, shortage
        staff_user = user('staff@%s.in' % schema, CustomUser.STAFF, 'Demo', 'Staff')
        staff = Staff.objects.get(admin=staff_user)
        if staff.department_id is None:
            staff.department = dept
            staff.save()

        admin_user = CustomUser.objects.get(email='admin@%s.in' % schema)
        guardians = []
        for index, (name, _relation, answer) in enumerate(GUARDIANS):
            guardian, created = Guardian.objects.get_or_create(phone='+91900000%04d' % (index + 1), defaults={'full_name': name})
            counts['Guardian'] = counts.get('Guardian', 0) + created
            if created and answer != Guardian.CONSENT_UNKNOWN:  # demo consent comes with evidence, like real consent must
                record_consent(guardian, answer, ConsentRecord.PAPER_FORM, user=admin_user, note='Demo data, not a real form')
            guardians.append(guardian)

        students = []
        for index, (first, last, guardian_index) in enumerate(STUDENTS):
            student_user = user('student%02d@%s.in' % (index + 1, schema), CustomUser.STUDENT, first, last)
            student = Student.objects.get(admin=student_user)
            if student.section_id is None:
                student.section = section
                student.roll_number = student.roll_number or 'D%d%03d' % (today.year % 100, index + 1)
                student.date_of_birth = student.date_of_birth or datetime.date(today.year - 18, 1 + index, 10)
                student.save()
            relation = GUARDIANS[guardian_index][1]
            get(StudentGuardian, {'student': student, 'guardian': guardians[guardian_index]},
                {'relation': relation, 'is_primary': True})
            students.append(student)
        demo_student = Student.objects.filter(admin__email='student@%s.in' % schema).first()
        if demo_student and demo_student.section_id is None:  # the login create_demo_college made
            demo_student.section = section
            demo_student.save()

        offerings = []
        for code, name, _period, credits in SUBJECTS:
            subject = get(Subject, {'regulation': reg, 'code': code},
                          {'programme': prog, 'semester': 1, 'name': name, 'credits': credits})
            offerings.append(get(SubjectOffering, {'subject': subject, 'section': section, 'term': term},
                                 {'faculty': staff, 'kind': SubjectOffering.CORE}))
        for offering in offerings:
            enrol_section_in_core(offering)

        days = weekdays_before(today, 10)
        marked = 0
        for (_code, _name, period, _credits), offering in zip(SUBJECTS, offerings, strict=True):
            for day_number, day in enumerate(days):
                if Attendance.objects.filter(offering=offering, date=day, period=period).exists():
                    continue  # never overwrite a class somebody has taken or edited
                absent = {}
                for index, student in enumerate(students):
                    # Karthik (index 3) misses every other class so the shortage warning has a case;
                    # everyone else misses the odd class.
                    if (index == 3 and day_number % 2 == 0) or (index != 3 and (index * 3 + day_number) % 11 == 0):
                        absent[student.pk] = attendance.ABSENT
                attendance.submit(admin_user, offering, day, period, absent, key='seed-%s-%s' % (offering.pk, day))
                marked += 1
        counts['classes marked'] = marked
        self.seed_fees(user, schema, batch, students, admin_user, today, counts)
        self.seed_obe(offerings[0], students, staff.admin, today, counts)
        return counts

    def seed_obe(self, offering, students, teacher, today, counts):
        """CO-PO: five COs for the first subject, a CO-PO map and one locked internal test with question-wise marks.
        Added only when the subject has no COs yet, so edits made through the app are never overwritten."""
        from obe import services as obe
        from obe.models import Assessment, CoPoMap, CourseOutcome, ProgrammeOutcome, Question, QuestionCO
        subject = offering.subject
        if CourseOutcome.objects.filter(subject=subject).exists():
            counts['course outcomes'] = 0
            return
        statements = ['Write simple Python programs using variables, expressions and input/output',
                      'Use conditionals and loops to solve problems', 'Decompose a problem into functions',
                      'Use lists, dictionaries and files to process data', 'Debug and test small programs']
        cos = [CourseOutcome.objects.create(subject=subject, code='CO%d' % n, statement=text, bloom_level=level, order=n)
               for n, (text, level) in enumerate(zip(statements, ['L2', 'L3', 'L3', 'L3', 'L4'], strict=True), start=1)]
        pos = {p.code: p for p in ProgrammeOutcome.objects.filter(po_set='NBA_UG_ENGG_GAPC4')}
        for co, cells in zip(cos, [{'PO1': 3, 'PO2': 2}, {'PO1': 2, 'PO2': 3, 'PO3': 1}, {'PO2': 2, 'PO3': 3},
                                   {'PO1': 2, 'PO5': 2}, {'PO4': 2, 'PO5': 3, 'PO11': 1}], strict=True):
            for code, strength in cells.items():
                CoPoMap.objects.create(course_outcome=co, outcome=pos[code], strength=strength)
        test = Assessment.objects.create(offering=offering, name='Internal test 1', held_on=today - datetime.timedelta(days=7),
                                         created_by=teacher)
        layout = [('1a', 2, {0: 100}), ('1b', 2, {1: 100}), ('2', 10, {1: 50, 2: 50}), ('3', 10, {3: 100}), ('4', 16, {4: 60, 2: 40})]
        questions = []
        for order, (label, maximum, shares) in enumerate(layout, start=1):
            q = Question.objects.create(assessment=test, label=label, max_marks=maximum, order=order, bloom_level='L3')
            for index, share in shares.items():
                QuestionCO.objects.create(question=q, course_outcome=cos[index], share=share)
            questions.append((q, maximum))
        entries = {}
        for i, student in enumerate(students):
            for j, (q, maximum) in enumerate(questions):
                if i == 6 and j >= 3:
                    entries[(student.pk, q.pk)] = (None, True)  # absent for the second half
                else:
                    entries[(student.pk, q.pk)] = (decimal.Decimal(maximum * ((i * 3 + j * 5) % 7 + 4)) / 10, False)
        obe.save_marks(test, entries, teacher)
        obe.lock(test, teacher)
        counts['course outcomes'] = len(cos)

    def seed_fees(self, user, schema, batch, students, admin_user, today, counts):
        """Fees: an Accounts login, a structure for the demo batch (one instalment overdue, one coming), charges, one approved
        concession and a few counter receipts. Only adds what is missing; never pays twice for the same demo student."""
        from fees import services as fees
        from fees.models import Concession, FeeHead, FeeStructure, Instalment, InstalmentAmount, Receipt

        accounts = user('accounts@%s.in' % schema, '6', 'Demo', 'Accounts')
        tuition, created = FeeHead.objects.get_or_create(name='Tuition', defaults={'order': 1})
        exam, _ = FeeHead.objects.get_or_create(name='Exam', defaults={'order': 2})
        FeeHead.objects.get_or_create(name='Bus', defaults={'order': 3, 'optional': True})
        structure, created = FeeStructure.objects.get_or_create(batch=batch, defaults={
            'name': 'B.Tech CSE %s' % batch.start_year, 'fine_kind': FeeStructure.FINE_PER_DAY, 'fine_amount': 50 * 100,
            'fine_cap': 1000 * 100})
        counts['fee structures'] = int(created)
        for number, due in ((1, today - datetime.timedelta(days=20)), (2, today + datetime.timedelta(days=60))):
            instalment, _ = Instalment.objects.get_or_create(structure=structure, number=number,
                                                             defaults={'name': 'Instalment %d' % number, 'due_date': due})
            for head, rupees in ((tuition, 40000), (exam, 2000)):
                InstalmentAmount.objects.get_or_create(instalment=instalment, head=head, defaults={'amount': rupees * 100})
        counts['fee charges'] = fees.apply_structure(structure, accounts)
        if students and not Concession.objects.filter(student=students[0]).exists():
            fees.request_concession(students[0], admin_user, approve=True, kind=Concession.PERCENT, percent=25, head=tuition,
                                    reason='merit', note='Demo data')
        paid = 0
        for student, rupees, mode in ((students[0], 31500, Receipt.CASH), (students[1], 42000, Receipt.UPI), (students[2], 10000, Receipt.CASH)) \
                if len(students) >= 3 else ():
            if Receipt.objects.filter(student=student).exists():
                continue
            fees.record_payment(student, rupees * 100, mode, today - datetime.timedelta(days=25), accounts,
                                'DEMO-UPI-%s' % student.pk if mode == Receipt.UPI else '')
            paid += 1
        counts['fee receipts'] = paid
