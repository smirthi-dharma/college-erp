"""college_management_system URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import PasswordResetView
from django.urls import include, path
from django.views.generic import RedirectView

from invitations.forms import ResetForm
from main_app.access import public_view

urlpatterns = [
    path("", include('main_app.urls')),
    path("", include('academics.urls')),
    path("", include('bulk_import.urls')),
    path("", include('attendance.urls')),
    path("", include('student360.urls')),
    path("", include('messaging.urls')),
    path("", include('dashboard.urls')),
    path("", include('fees.urls')),
    path("", include('obe.urls')),
    path("", include('privacy.urls')),
    path("", include('invitations.urls')),
    path("", include('naac.urls')),
    path("", include('certificates.urls')),
    path("", include('iqac.urls')),
    # "Forgot your password?" also for imported people who never had a password (docs/INVITATIONS_ACCEPTANCE.md, V4)
    path("accounts/password_reset/", PasswordResetView.as_view(form_class=ResetForm), name='password_reset'),
    # The inherited code had no registration/login.html (500). Login lives at "/".
    path("accounts/login/", public_view(RedirectView.as_view(pattern_name='login_page'))),
    path("accounts/", include("django.contrib.auth.urls")),
    path(settings.ADMIN_URL, admin.site.urls),
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)  # uploads are never served from a URL (see main_app/photos.py)
