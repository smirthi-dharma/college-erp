from django.urls import path

from . import views

urlpatterns = [
    path('timetable/', views.timetable_home, name='timetable_home'),
    path('timetable/manage/', views.timetable_manage, name='timetable_manage'),
    path('timetable/slots/<int:pk>/edit/', views.timetable_edit, name='timetable_edit'),
    path('timetable/slots/<int:pk>/delete/', views.timetable_delete, name='timetable_delete'),
    path('timetable/rooms/', views.classroom_manage, name='classroom_manage'),
    path('timetable/rooms/<int:pk>/edit/', views.classroom_edit, name='classroom_edit'),
    path('timetable/rooms/<int:pk>/delete/', views.classroom_delete, name='classroom_delete'),
]
