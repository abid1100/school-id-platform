from django.urls import path

from . import views

app_name = 'shoot'
urlpatterns = [
    path('ops/', views.scope_list, name='scope_list'),
    path('teacher/', views.teacher_list, name='teacher_list'),
    path('teacher/<int:pk>/', views.prepare, name='prepare'),
    path('capture/', views.capture_list, name='capture_list'),
    path('capture/<int:pk>/', views.capture_session, name='capture_session'),
    path('capture/<int:pk>/tap/', views.tap, name='tap'),
    path('studio/', views.studio_list, name='studio_list'),
    path('studio/<int:pk>/', views.studio_session, name='studio_session'),
    path('studio/<int:pk>/report/<int:report_pk>/', views.report, name='report'),
]
