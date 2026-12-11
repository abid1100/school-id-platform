from datetime import timedelta
from uuid import uuid4
from django.shortcuts import render,redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from portal.access import require_role
from .pilot_readiness import PilotCheck, PilotAdmission, checks, admission_blockers, record_admission

KINDS=tuple(PilotCheck._meta.get_field('kind').choices)
@require_role('ops')
@require_http_methods(['GET','POST'])
def evidence(request,school_id):
 if request.membership.school_id!=school_id: return _404()
 school=request.membership.school
 if request.method=='POST':
  values={k:request.POST.get(k,'').strip() for k in ('kind','summary','equipment')}
  if values['kind'] not in dict(KINDS): return render(request,'operations/pilot.html',{'error':'Select a rehearsal type.','kinds':KINDS})
  if not values['summary'] or not values['equipment']: return render(request,'operations/pilot.html',{'error':'Summary and equipment profile are required.','kinds':KINDS})
  kind=values['kind'];data={}
  if kind=='forms':
   try: data={k:int(request.POST.get(k,'0')) for k in ('attempt','expected','units')}
   except ValueError: return render(request,'operations/pilot.html',{'error':'Counts must be integers.','kinds':KINDS})
   if not (data['attempt']==data['expected']==data['units'] and data['attempt']>0): return render(request,'operations/pilot.html',{'error':'Form proof must cover at least one family, with matching attempt/expected/saved counts.','kinds':KINDS})
  if kind=='forms': data['duplicate']=request.POST.get('duplicate') in ('on','True')
  if kind=='queue': data={k:request.POST.get(k)=='on' for k in ('multiworker','lease','worker','recovery')}
  if kind=='photos':
   count=request.POST.get('photos','')
   if not count.isascii() or not count.isdigit() or len(count)>6: return render(request,'operations/pilot.html',{'error':'Enter a photo count.','kinds':KINDS})
   data={'hold':request.POST.get('hold')=='on','photos':int(count)}
  if kind=='text': data={'independent':request.POST.get('independent')=='on'}
  if kind=='fees': data={'attempt':1 if request.POST.get('fee_verified')=='on' else 0}
  PilotCheck.objects.create(school=school,actor=request.user,proof=uuid4(),kind=kind,summary=values['summary'][:140],equipment=values['equipment'][:180],data=data)
  return redirect(request.path)
 blockers=admission_blockers(school,request.GET.get('equipment',''))
 return render(request,'operations/pilot.html',{'school':school,'kinds':KINDS,'evidence':checks(school),'blockers':blockers,'admissions':PilotAdmission.objects.filter(school=school).order_by('-created')[:20]})

@require_role('ops')
@require_http_methods(['GET','POST'])
def invalidate(request,school_id,check_id):
 if request.membership.school_id!=school_id: return _404()
 c=PilotCheck.objects.filter(school=request.membership.school,proof=check_id,invalidation__isnull=True).first()
 if c is None: return _404()
 if request.method=='POST' and request.POST.get('reason','').strip():
  from .pilot_readiness import PilotSupersession
  PilotSupersession.objects.create(pilot_check=c,actor=request.user,reason=request.POST['reason'][:180]);return redirect('operations:evidence',school_id=school_id)
 return render(request,'operations/invalidate.html',{'check':c})

@require_role('ops')
@require_http_methods(['GET','POST'])
def admission(request,school_id):
 if request.membership.school_id!=school_id:return _404()
 equipment=request.GET.get('equipment','')
 if request.method=='POST' and equipment:
  from urllib.parse import urlencode
  try: record_admission(request.membership.school,request.user,equipment)
  except ValueError as exc: return render(request,'operations/admission.html',{'equipment':equipment,'blockers':[str(exc)]})
  return redirect(request.path+'?'+urlencode({'equipment':equipment}))
 return render(request,'operations/admission.html',{'equipment':equipment,'blockers':admission_blockers(request.membership.school,equipment)})

def _404():
 from django.http import Http404
 raise Http404
