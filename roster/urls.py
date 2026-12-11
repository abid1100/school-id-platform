from django.urls import path

from . import views

app_name = 'roster'
urlpatterns = [
    path('parent/<uuid:pk>/', views.claim, name='claim'),
    path('teacher/<int:pk>/', views.section_review, name='section'),
    path('teacher/<int:pk>/claim/<uuid:child_pk>/', views.correct, name='correct'),
]
