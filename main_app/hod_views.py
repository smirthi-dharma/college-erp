import json
import logging
import smtplib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.files.storage import default_storage
from django.core.mail import BadHeaderError, send_mail
from django.db.models import ProtectedError
from django.http import JsonResponse
from django.shortcuts import HttpResponse, get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST

from .access import COLLEGE_ADMIN, role_required
from .forms import *
from .models import *
from .utils import js_json

logger = logging.getLogger(__name__)


@role_required(COLLEGE_ADMIN)
def admin_home(request):
    """The inherited home page. A fixed number of queries (about ten) however many students the college has."""
    from django.db.models import Count, Q

    from academics.models import Enrolment, Programme, Subject, SubjectOffering
    total_staff = Staff.objects.count()
    total_students = Student.objects.count()
    total_subject = Subject.objects.count()
    total_course = Programme.objects.count()

    offering_list, attendance_list, student_count_list_in_subject = [], [], []
    offerings = (SubjectOffering.objects.select_related('subject').order_by('pk')
                 .annotate(classes=Count('attendance', distinct=True),
                           enrolled=Count('enrolment', filter=Q(enrolment__status=Enrolment.ACTIVE), distinct=True)))[:30]
    for offering in offerings:
        offering_list.append(offering.subject.code[:7])
        attendance_list.append(offering.classes)
        student_count_list_in_subject.append(offering.enrolled)

    students_per_programme = dict(Student.objects.filter(section__isnull=False).order_by()
                                  .values_list('section__batch__programme').annotate(n=Count('pk')))
    programme_name_list, subject_count_list, student_count_list_in_course = [], [], []
    for programme in Programme.objects.order_by('pk').annotate(subjects=Count('subject', distinct=True)):
        programme_name_list.append(programme.name)
        subject_count_list.append(programme.subjects)
        student_count_list_in_course.append(students_per_programme.get(programme.pk, 0))

    # For Students: one query for the names and one for all the attendance counts
    totals = {row['student_id']: row for row in AttendanceReport.objects.order_by().values('student_id').annotate(
        present=Count('pk', filter=Q(status__in=['present', 'on_duty'])), absent=Count('pk', filter=Q(status='absent')))}
    student_attendance_present_list, student_attendance_leave_list, student_name_list = [], [], []
    for pk, first_name in Student.objects.order_by('pk').values_list('pk', 'admin__first_name'):
        row = totals.get(pk, {})
        student_attendance_present_list.append(row.get('present', 0))
        student_attendance_leave_list.append(row.get('absent', 0))
        student_name_list.append(first_name)

    context = {
        'page_title': "Administrative Dashboard",
        'total_students': total_students,
        'total_staff': total_staff,
        'total_course': total_course,
        'total_subject': total_subject,
        'subject_list': js_json(offering_list),
        'attendance_list': js_json(attendance_list),
        'student_attendance_present_list': js_json(student_attendance_present_list),
        'student_attendance_leave_list': js_json(student_attendance_leave_list),
        "student_name_list": js_json(student_name_list),
        "student_count_list_in_subject": js_json(student_count_list_in_subject),
        "student_count_list_in_course": js_json(student_count_list_in_course),
        "course_name_list": js_json(programme_name_list),
    }
    return render(request, 'hod_template/home_content.html', context)


@role_required(COLLEGE_ADMIN)
def add_staff(request):
    form = StaffForm(request.POST or None, request.FILES or None)
    context = {'form': form, 'page_title': 'Add Staff'}
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password')
            department = form.cleaned_data.get('department')
            passport = request.FILES.get('profile_pic')
            fs = default_storage
            filename = fs.save(passport.name, passport)
            stored_name = filename  # the storage name; the picture is served by the photo view, never by URL
            try:
                user = CustomUser.objects.create_user(
                    email=email, password=password, user_type=2, first_name=first_name, last_name=last_name, profile_pic=stored_name)
                user.gender = gender
                user.address = address
                user.phone = form.cleaned_data.get('phone', '')
                user.staff.department = department
                user.staff.employee_id = form.cleaned_data.get('employee_id')
                user.save()
                user.staff.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_staff'))

            except Exception:
                logger.exception('HoD action failed')
                messages.error(request, "Could Not Add ")
        else:
            messages.error(request, "Please fulfil all requirements")

    return render(request, 'hod_template/add_staff_template.html', context)


@role_required(COLLEGE_ADMIN)
def add_student(request):
    student_form = StudentForm(request.POST or None, request.FILES or None)
    context = {'form': student_form, 'page_title': 'Add Student'}
    if request.method == 'POST':
        if student_form.is_valid():
            first_name = student_form.cleaned_data.get('first_name')
            last_name = student_form.cleaned_data.get('last_name')
            address = student_form.cleaned_data.get('address')
            email = student_form.cleaned_data.get('email')
            gender = student_form.cleaned_data.get('gender')
            password = student_form.cleaned_data.get('password')
            section = student_form.cleaned_data.get('section')
            passport = request.FILES['profile_pic']
            fs = default_storage
            filename = fs.save(passport.name, passport)
            stored_name = filename  # the storage name; the picture is served by the photo view, never by URL
            try:
                user = CustomUser.objects.create_user(
                    email=email, password=password, user_type=3, first_name=first_name, last_name=last_name, profile_pic=stored_name)
                user.gender = gender
                user.address = address
                user.phone = student_form.cleaned_data.get('phone', '')
                user.student.section = section
                user.student.roll_number = student_form.cleaned_data.get('roll_number')
                user.student.date_of_birth = student_form.cleaned_data.get('date_of_birth')
                user.save()
                user.student.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_student'))
            except Exception:
                logger.exception('HoD action failed')
                messages.error(request, "Could Not Add: ")
        else:
            messages.error(request, "Could Not Add: ")
    return render(request, 'hod_template/add_student_template.html', context)


@role_required(COLLEGE_ADMIN)
def manage_staff(request):
    allStaff = CustomUser.objects.filter(user_type=2)
    context = {
        'allStaff': allStaff,
        'page_title': 'Manage Staff'
    }
    return render(request, "hod_template/manage_staff.html", context)


@role_required(COLLEGE_ADMIN)
def manage_student(request):
    students = CustomUser.objects.filter(user_type=3)
    context = {
        'students': students,
        'page_title': 'Manage Students'
    }
    return render(request, "hod_template/manage_student.html", context)


@role_required(COLLEGE_ADMIN, strict=True)
@require_POST
def send_account_setup_email(request, user_id):
    user = get_object_or_404(
        CustomUser,
        pk=user_id,
        user_type__in=(CustomUser.STUDENT, CustomUser.STAFF),
    )
    list_url = reverse('manage_staff' if user.user_type == CustomUser.STAFF else 'manage_student')
    if request.POST.get('confirmed_email') != 'yes':
        messages.error(request, 'Confirm that you verified this email address with the account holder.')
        return redirect(list_url)
    if not user.is_active:
        messages.error(request, 'This account is inactive; no setup email was sent.')
        return redirect(list_url)
    if user.has_usable_password():
        messages.error(request, 'This account already has a password. Use the password-reset page instead.')
        return redirect(list_url)
    if not user.email:
        messages.error(request, 'This account has no email address.')
        return redirect(list_url)

    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    confirm_path = reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token})
    setup_url = request.build_absolute_uri(confirm_path)
    body = render_to_string('registration/account_setup_email.txt', {'setup_url': setup_url})
    try:
        sent = send_mail(
            'Set up your College ERP password',
            body,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException, BadHeaderError):
        logger.exception('Account setup email delivery failed for user id %s', user.pk)
        messages.error(request, 'The email could not be sent. Check the email settings and try again.')
        return redirect(list_url)
    if sent:
        messages.success(request, 'A one-time password setup link was sent.')
    else:
        messages.error(request, 'The email could not be sent. Check the email settings and try again.')
    return redirect(list_url)


@role_required(COLLEGE_ADMIN)
def edit_staff(request, staff_id):
    staff = get_object_or_404(Staff, id=staff_id)
    form = StaffForm(request.POST or None, instance=staff)
    context = {
        'form': form,
        'staff_id': staff_id,
        'page_title': 'Edit Staff'
    }
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password') or None
            department = form.cleaned_data.get('department')
            passport = request.FILES.get('profile_pic') or None
            try:
                user = CustomUser.objects.get(id=staff.admin.id)
                user.username = username
                user.email = email
                if password is not None:
                    user.set_password(password)
                if passport is not None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    stored_name = filename  # the storage name; the picture is served by the photo view, never by URL
                    user.profile_pic = stored_name
                user.first_name = first_name
                user.last_name = last_name
                user.gender = gender
                user.address = address
                user.phone = form.cleaned_data.get('phone', '')
                staff.department = department
                staff.employee_id = form.cleaned_data.get('employee_id')
                user.save()
                staff.save()
                messages.success(request, "Successfully Updated")
                return redirect(reverse('edit_staff', args=[staff_id]))
            except Exception:
                logger.exception('HoD action failed')
                messages.error(request, "Could Not Update ")
        else:
            messages.error(request, "Please fil form properly")
    return render(request, "hod_template/edit_staff_template.html", context)


@role_required(COLLEGE_ADMIN)
def edit_student(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    form = StudentForm(request.POST or None, instance=student)
    context = {
        'form': form,
        'student_id': student_id,
        'page_title': 'Edit Student'
    }
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password') or None
            section = form.cleaned_data.get('section')
            passport = request.FILES.get('profile_pic') or None
            try:
                user = CustomUser.objects.get(id=student.admin.id)
                if passport is not None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    stored_name = filename  # the storage name; the picture is served by the photo view, never by URL
                    user.profile_pic = stored_name
                user.username = username
                user.email = email
                if password is not None:
                    user.set_password(password)
                user.first_name = first_name
                user.last_name = last_name
                user.gender = gender
                user.address = address
                user.phone = form.cleaned_data.get('phone', '')
                student.roll_number = form.cleaned_data.get('roll_number')
                student.date_of_birth = form.cleaned_data.get('date_of_birth')
                student.section = section
                user.save()
                student.save()
                messages.success(request, "Successfully Updated")
                return redirect(reverse('edit_student', args=[student_id]))
            except Exception:
                logger.exception('HoD action failed')
                messages.error(request, "Could Not Update ")
        else:
            messages.error(request, "Please Fill Form Properly!")
    return render(request, "hod_template/edit_student_template.html", context)


@role_required(COLLEGE_ADMIN)
@require_POST
def check_email_availability(request):
    email = request.POST.get("email")
    try:
        user = CustomUser.objects.filter(email=email).exists()
        if user:
            return HttpResponse(True)
        return HttpResponse(False)
    except Exception:
        return HttpResponse(False)










@role_required(COLLEGE_ADMIN)
def admin_view_attendance(request):
    from academics.models import SubjectOffering
    context = {
        'offerings': SubjectOffering.objects.select_related('subject', 'section__batch', 'term'),
        'page_title': 'View Attendance'
    }
    return render(request, "hod_template/admin_view_attendance.html", context)


@role_required(COLLEGE_ADMIN)
@require_POST
def get_admin_attendance(request):
    attendance = get_object_or_404(
        Attendance, id=request.POST.get('attendance_date_id'), offering_id=request.POST.get('offering'))
    json_data = [
        {"status": str(report.status), "name": str(report.student)}
        for report in AttendanceReport.objects.filter(attendance=attendance)
    ]
    return JsonResponse(json.dumps(json_data), safe=False)


@role_required(COLLEGE_ADMIN)
def admin_view_profile(request):
    admin = get_object_or_404(Admin, admin=request.user)
    form = AdminForm(request.POST or None, request.FILES or None,
                     instance=admin)
    context = {'form': form,
               'page_title': 'View/Edit Profile'
               }
    if request.method == 'POST':
        try:
            if form.is_valid():
                first_name = form.cleaned_data.get('first_name')
                last_name = form.cleaned_data.get('last_name')
                password = form.cleaned_data.get('password') or None
                passport = request.FILES.get('profile_pic') or None
                custom_user = admin.admin
                if password is not None:
                    custom_user.set_password(password)
                if passport is not None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    stored_name = filename  # the storage name; the picture is served by the photo view, never by URL
                    custom_user.profile_pic = stored_name
                custom_user.first_name = first_name
                custom_user.last_name = last_name
                custom_user.save()
                messages.success(request, "Profile Updated!")
                return redirect(reverse('admin_view_profile'))
            else:
                messages.error(request, "Invalid Data Provided")
        except Exception:
            logger.exception('HoD action failed')
            messages.error(
                request, "Error Occured While Updating Profile ")
    return render(request, "hod_template/admin_view_profile.html", context)










@role_required(COLLEGE_ADMIN)
@require_POST
def delete_staff(request, staff_id):
    staff = get_object_or_404(CustomUser, staff__id=staff_id)
    try:
        staff.delete()
    except ProtectedError:
        messages.error(request, "This teacher still teaches subjects. Give those subjects to another teacher first.")
        return redirect(reverse('manage_staff'))
    messages.success(request, "Staff deleted successfully!")
    return redirect(reverse('manage_staff'))


@role_required(COLLEGE_ADMIN)
@require_POST
def delete_student(request, student_id):
    student = get_object_or_404(CustomUser, student__id=student_id)
    student.delete()
    messages.success(request, "Student deleted successfully!")
    return redirect(reverse('manage_student'))


