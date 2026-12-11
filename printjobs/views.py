import re
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.db import transaction
from django.views.decorators.http import require_POST
from portal.access import require_role
from shoot.models import Manifest
from shoot.scope import sessions_for
from schooldesk.models import Child
from .selection import PortraitSelection

@require_role('studio')
@require_POST
@transaction.atomic
def select(request, manifest_pk):
    m=get_object_or_404(Manifest,pk=manifest_pk,session__in=sessions_for(request,'studio').filter(ended_ms__isnull=False))
    try: roll=int(request.POST.get('roll',''))
    except ValueError: return HttpResponse('Invalid roll',status=400)
    frame=request.POST.get('frame',''); result=m.result
    rolls=[r['roll'] for r in result['rows'] if frame in r['frames']]
    sets=[s for s in result.get('reviewed_sets',[]) if frame in s['frames']]
    digest=next((f.get('sha256','') for f in m.frames if f['id']==frame),'')
    child=Child.objects.select_for_update().filter(section=m.session.scope.section,roll=roll).first()
    if (not child or rolls!=[roll] or roll not in m.session.roster or len(sets)!=1
        or sets[0]['conflict'] is not False or not sets[0]['number'] or result.get('clock_uncertain')
        or any(h['id']==frame for h in result['holds']) or not re.fullmatch('[0-9a-f]{64}',digest)
        or sum(f.get('sha256')==digest for f in m.frames)!=1 or m.session.manifests.latest('pk').pk!=m.pk):
        return HttpResponse('Not an eligible frame for this roll. Nothing saved.',status=409)
    PortraitSelection.objects.update_or_create(manifest=m,child=child,defaults=dict(frame=frame,roll=roll,photo_sha256=digest,actor=request.user))
    return redirect('shoot:report',pk=m.session_id,report_pk=m.pk)


def proofs(request):
    raise NotImplementedError


def approve(request, selection_pk):
    raise NotImplementedError


def jobs(request):
    raise NotImplementedError


def issue(request, selection_pk):
    raise NotImplementedError


def download(request, job_id):
    raise NotImplementedError


def verify(request, job_id):
    raise NotImplementedError
