from django.urls import path

from . import views

urlpatterns = [
    path('admissions/', views.application_list, name='admission_application_list'),
    path('admissions/cycles/', views.cycle_list, name='admission_cycle_list'),
    path('admissions/cycles/add/', views.cycle_create, name='admission_cycle_create'),
    path('admissions/cycles/<int:pk>/edit/', views.cycle_edit, name='admission_cycle_edit'),
    path('admissions/applications/add/', views.application_create, name='admission_application_create'),
    path('admissions/applications/<int:pk>/', views.application_detail, name='admission_application_detail'),
    path('admissions/applications/<int:pk>/edit/', views.application_edit, name='admission_application_edit'),
    path('admissions/applications/<int:pk>/review/', views.application_review, name='admission_application_review'),
    path('admissions/applications/<int:pk>/transition/', views.application_transition, name='admission_application_transition'),
    path('admissions/applications/<int:pk>/documents/add/', views.application_document_upload, name='admission_document_upload'),
    path('admissions/applications/<int:pk>/enroll/', views.application_enroll, name='admission_application_enroll'),
    path('admissions/documents/<int:pk>/review/', views.application_document_review, name='admission_document_review'),
    path('admissions/documents/<int:pk>/download/', views.application_document_download, name='admission_document_download'),
]
