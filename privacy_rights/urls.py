from django.urls import path

from . import views

urlpatterns = [
    path('privacy/requests/', views.request_list, name='privacy_request_list'),
    path('privacy/requests/new/', views.request_new, name='privacy_request_new'),
    path('privacy/requests/<int:pk>/', views.request_detail, name='privacy_request_detail'),
    path('privacy/requests/<int:pk>/export.json', views.request_export, name='privacy_request_export'),
    path('privacy/requests/<int:pk>/review/', views.request_review, name='privacy_request_review'),
]
