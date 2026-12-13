from django.urls import path

from . import views

urlpatterns = [
    path('iqac/members/', views.iqac_members, name='iqac_members'),
]
