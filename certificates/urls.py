from django.urls import path

from . import views

urlpatterns = [
    path('certificates/', views.certificate_list, name='certificate_list'),
    path('certificates/settings/', views.certificate_settings, name='certificate_settings'),
    path('certificates/student/<int:pk>/', views.certificate_student, name='certificate_student'),
    path('certificates/student/<int:pk>/bonafide/', views.certificate_bonafide, name='certificate_bonafide'),
    path('certificates/student/<int:pk>/tc/', views.certificate_tc, name='certificate_tc'),
    path('certificates/<int:pk>/', views.certificate_print, name='certificate_print'),
    path('certificates/<int:pk>/cancel/', views.certificate_cancel, name='certificate_cancel'),
    path('verify/<str:code>/', views.certificate_verify, name='certificate_verify'),
]
