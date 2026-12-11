from django.urls import path
from . import views

app_name = 'schooldesk'
urlpatterns = [
    path('vp/', views.vp, name='vp'),
    path('vp/requests/<int:pk>/approve/', views.approve, name='approve'),
    path('vp/children/<uuid:pk>/guardian/', views.guardian, name='guardian'),
    path('teacher/', views.teacher, name='teacher'),
    path('teacher/sections/<int:pk>/rolls/', views.add_roll, name='add_roll'),
    path('parent/', views.parent, name='parent'),
    path('parent/<uuid:pk>/', views.child_form, name='child'),
]
