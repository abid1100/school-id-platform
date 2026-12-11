from django.urls import path

from . import views

app_name = 'printjobs'
urlpatterns = [
    path('studio/<int:manifest_pk>/', views.select, name='select'),
]
