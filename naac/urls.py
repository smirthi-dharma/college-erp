from django.urls import path

from . import views

urlpatterns = [
    path('naac/', views.naac_home, name='naac_home'),
    path('naac/figures/', views.naac_figures, name='naac_figures'),
    path('naac/export/', views.naac_export, name='naac_export'),
]
