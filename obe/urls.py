from django.urls import path

from . import views

urlpatterns = [
    path('obe/', views.obe_home, name='obe_home'),
    path('obe/regulation/<int:regulation_id>/', views.obe_rules, name='obe_rules'),
    path('obe/programme/<int:programme_id>/psos/', views.obe_psos, name='obe_psos'),
    path('obe/pso/<int:pk>/delete/', views.obe_pso_delete, name='obe_pso_delete'),
    path('obe/subject/<int:subject_id>/', views.obe_subject, name='obe_subject'),
    path('obe/co/<int:pk>/delete/', views.obe_co_delete, name='obe_co_delete'),
    path('obe/offering/<int:offering_id>/', views.obe_offering, name='obe_offering'),
    path('obe/offering/<int:offering_id>/export/', views.obe_offering_export, name='obe_offering_export'),
    path('obe/offering/<int:offering_id>/snapshot/', views.obe_snapshot, name='obe_snapshot'),
    path('obe/offering/<int:offering_id>/assessment/new/', views.obe_assessment_new, name='obe_assessment_new'),
    path('obe/assessment/<int:pk>/', views.obe_assessment, name='obe_assessment'),
    path('obe/assessment/<int:pk>/marks/', views.obe_marks, name='obe_marks'),
    path('obe/assessment/<int:pk>/lock/', views.obe_lock, name='obe_lock'),
    path('obe/assessment/<int:pk>/unlock/', views.obe_unlock, name='obe_unlock'),
    path('obe/question/<int:pk>/delete/', views.obe_question_delete, name='obe_question_delete'),
    path('obe/batch/<int:batch_id>/', views.obe_batch, name='obe_batch'),
    path('obe/batch/<int:batch_id>/export/', views.obe_batch_export, name='obe_batch_export'),
]
