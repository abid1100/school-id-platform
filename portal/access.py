from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.views.decorators.cache import never_cache
from .models import Membership

LANDINGS = {**{r:f'/school/{r}/' for r in ('vp','teacher','parent')}, **{r:f'/work/{r}/' for r in ('photographer','collector','studio','finance','ops')}}

def require_role(*roles):
    def wrap(view):
        @never_cache
        @login_required
        @wraps(view)
        def protected(request, *args, **kwargs):
            membership = Membership.objects.select_related('school').filter(user=request.user, active=True, role__in=roles).first()
            if not membership: raise PermissionDenied
            request.membership = membership
            return view(request, *args, **kwargs)
        return protected
    return wrap
