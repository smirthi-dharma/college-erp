"""The Django admin, reserved for our own (platform) staff.

Reaching any admin page needs ALL of:
  1. an active staff account that is a superuser (the usual admin rule),
  2. an e-mail listed in PLATFORM_ADMIN_EMAILS (environment), so a college user can never qualify
     even if someone flags their account as staff/superuser,
  3. a one-time code from the person's authenticator app, entered at this login (django-otp TOTP).
College users (HoD, staff, students) therefore never get in. Changes made here are saved through the
ORM, so the audit log records them with the admin as the actor.
"""
from django.conf import settings
from django_otp.admin import OTPAdminSite


class PlatformAdminSite(OTPAdminSite):
    def __init__(self, name='admin'):
        super().__init__(name)

    def get_urls(self):
        from functools import partial, update_wrapper

        from django.urls import path

        from . import platform_views as v

        def wrap(view):
            inner = self.admin_view(update_wrapper(partial(view, self), view))
            inner.platform_admin_view = True  # LoginCheckMiddleWare: guarded by admin_view (has_permission below)
            return inner
        return [
            path('colleges/', wrap(v.colleges), name='platform_colleges'),
            path('colleges/onboard/', wrap(v.onboard), name='platform_onboard'),
            path('colleges/<int:pk>/link/', wrap(v.new_link), name='platform_new_link'),
            path('colleges/<int:pk>/pause/', wrap(v.pause), name='platform_pause'),
            path('colleges/<int:pk>/resume/', wrap(v.resume), name='platform_resume'),
            path('colleges/<int:pk>/plan/', wrap(v.set_plan), name='platform_plan'),
        ] + super().get_urls()

    def has_permission(self, request):
        user = request.user
        return bool(
            super().has_permission(request)  # active + staff + OTP-verified in this session
            and user.is_superuser
            and (user.email or '').lower() in settings.PLATFORM_ADMIN_EMAILS
        )

