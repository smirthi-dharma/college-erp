from django.urls import path

from . import views

urlpatterns = [
    path('privacy-notice/', views.notice, name='privacy_notice'),
    path('privacy/', views.home, name='privacy_home'),
    path('privacy/settings/', views.settings_page, name='privacy_settings'),
    path('privacy/requests/new/', views.request_new, name='privacy_request_new'),
    path('privacy/requests/<int:pk>/', views.request_detail, name='privacy_request'),
    path('privacy/students/<int:pk>/export/', views.student_export, name='privacy_export'),
    path('privacy/students/<int:pk>/erase/', views.student_erase, name='privacy_erase'),
    path('privacy/me/', views.me, name='privacy_me'),
    path('privacy/me/export/', views.me_export, name='privacy_me_export'),
]
