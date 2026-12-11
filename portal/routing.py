from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.shortcuts import redirect
from django.views.generic import TemplateView
from . import phone
from .access import require_role, LANDINGS

@require_role(*LANDINGS)
def home(request): return redirect(LANDINGS[request.membership.role])

urlpatterns = [path('',home,name='home'),path('login/',phone.start,name='login'),path('login/code/',phone.verify,name='otp_code'),path('logout/',LogoutView.as_view(),name='logout'),path('guide/',TemplateView.as_view(template_name='guide.html'),name='guide')]
