from django.urls import path
from . import views,pilot_views

app_name = 'operations'
urlpatterns = [
    path('photographer/', views.photographer, name='photographer'),
    path('collector/', views.collector, name='collector'),
    path('studio/', views.studio, name='studio'),
    path('finance/', views.finance, name='finance'),
    path('ops/', views.ops, name='ops'),
    path('pilot/<int:school_id>/', pilot_views.evidence, name='evidence'),
    path('pilot/<int:school_id>/<uuid:check_id>/invalidate/', pilot_views.invalidate, name='invalidate'),
    path('pilot/<int:school_id>/admission/', pilot_views.admission, name='admission'),
]
