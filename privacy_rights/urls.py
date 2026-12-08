from django.urls import path

from . import views

urlpatterns = [
    path('privacy/notice/', views.privacy_notice, name='privacy_notice'),
    path('privacy/settings/', views.privacy_notice_settings, name='privacy_notice_settings'),
    path('privacy/requests/', views.request_list, name='privacy_request_list'),
    path('privacy/requests/new/', views.request_new, name='privacy_request_new'),
    path('privacy/requests/<int:pk>/', views.request_detail, name='privacy_request_detail'),
    path('privacy/requests/<int:pk>/export.json', views.request_export, name='privacy_request_export'),
    path('privacy/requests/<int:pk>/review/', views.request_review, name='privacy_request_review'),
]
