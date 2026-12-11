"""Rehearse pilot decisions with synthetic evidence only. Never an order release."""
from django.utils import timezone
from .models import PilotCheck, PilotAdmission, PilotSupersession

# Compatibility aliases for existing tests and callers.
PilotCheck.SCHOOL='school';PilotCheck.CONTRACT='contract';PilotCheck.PHOTOS='photos';PilotCheck.TEXT='text';PilotCheck.FORMS='forms';PilotCheck.QUEUE='queue';PilotCheck.HOLDS='holds';PilotCheck.HANDOFFS='handoffs';PilotCheck.DIRECTION='direction';PilotCheck.FEES='fees';PilotCheck.PDF='pdf';PilotCheck.INCIDENTS='incidents';PilotCheck.EQUIPMENT='equipment'


def checks(school,now=None):
    return PilotCheck.objects.filter(school=school,invalidation__isnull=True).exclude(expires__isnull=False,expires__lte=now or timezone.now())


# Compatibility for callers that imported the old check relation name.
PilotCheck.superseded = property(lambda self: getattr(self,'invalidation',None))


def admission_blockers(school,profile='',now=None):
    if not profile: return ['equipment profile required']
    kinds=[k for k,_ in PilotCheck._meta.get_field('kind').choices]
    found=list(checks(school,now)); bykind={k:[c for c in found if c.kind==k] for k in kinds}
    missing=[k+' rehearsal missing' for k,v in bykind.items() if not v]
    for c in found:
        if c.equipment and c.equipment!=profile: missing.append(f'{c.kind} belongs to another equipment profile')
        d=c.data
        if c.kind=='forms':
            if not (d.get('attempt')==d.get('expected')==d.get('units') and d.get('duplicate') is True and d.get('attempt',0)>0): missing.append('forms did not verify every family and retries')
        if c.kind=='queue':
            for k in ('multiworker','lease','worker','recovery'):
                if d.get(k) is not True: missing.append('queue '+k+' missing')
        if c.kind=='photos' and not (d.get('hold') is True and type(d.get('photos')) is int and d['photos']>=0): missing.append('unknown photos not held')
        if c.kind=='text' and not d.get('independent'): missing.append('text needs second checker')
        if c.kind=='fees' and (type(d.get('attempt')) is not int or d['attempt'] < 1): missing.append('invalid fee proof')
    return missing


def record_admission(school,actor,equipment,now=None):
    now=now or timezone.now(); found=list(checks(school,now))
    if not found: raise ValueError('No usable rehearsal evidence.')
    if not equipment: raise ValueError('An equipment profile is required.')
    blockers=admission_blockers(school,equipment,now)
    return PilotAdmission.objects.create(school=school,actor=actor,revision='v1',equipment=equipment,valid=not blockers,blockers=blockers)
