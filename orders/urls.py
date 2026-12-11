from django.urls import path
from . import views

app_name = 'orders'
urlpatterns = [
    path('vp/', views.vp, name='vp'),
    path('vp/<int:order_id>/issue/', views.issue, name='issue'),
    path('finance/', views.finance, name='finance'),
    path('parent/', views.parent, name='parent'),
    path('parent/<uuid:child_id>/open/', views.open_order, name='open'),
]
