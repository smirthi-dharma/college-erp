from django.urls import path

from . import views

urlpatterns = [
    path('invitations/', views.home, name='invitations_home'),
    path('invitations/send/', views.send, name='invitations_send'),
    path('invitations/<int:pk>/send/', views.send_one, name='invitations_send_one'),
]
