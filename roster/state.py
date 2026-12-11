import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from functools import wraps

from django.db import OperationalError, connection, transaction
from django.db.models import Exists, F, OuterRef, Subquery
from django.http import Http404, HttpResponse

from schooldesk.models import Child, FormRevision, GuardianLink, Section

from .models import RollClaim


def revision_for(*values):
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


def with_guardian_proof(children):
    proof = GuardianLink.objects.filter(child=OuterRef('pk'), school=OuterRef('section__school_id'),
                                        parent=OuterRef('parent_id')).order_by('-pk')
    return children.annotate(guardian_proof=Subquery(proof.values('pk')[:1]))


def teacher_sections(request):
    school = request.membership.school
    return Section.objects.filter(school=school, teacher=request.user, teacher__is_active=True,
                                  teacher__membership__school=school, teacher__membership__role='teacher',
                                  teacher__membership__active=True)


def lock_section(sections):
    # First statement of a POST transaction: a real scoped UPDATE obtains a
    # section writer lock on PostgreSQL and a write transaction on SQLite.
    if not sections.update(name=F('name')):
        raise Http404


def section_write(view):
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if request.method != 'POST':
            return view(request, *args, **kwargs)
        try:
            with transaction.atomic():
                return view(request, *args, **kwargs)
        except OperationalError as exc:
            code = getattr(exc.__cause__, 'sqlite_errorcode', 0)
            if connection.vendor != 'sqlite' or (code & 255) not in (5, 6):
                raise
            return HttpResponse('Synthetic roster is busy. Reopen the page and review before retrying.', status=409)
    return guarded


@dataclass
class Row:
    child: Child
    claim: RollClaim | None
    issue: str = ''


class RosterState:
    def __init__(self, section):
        self.approval = section.roster_approvals.order_by('-pk').first()
        children = section.children.order_by('roll').select_related('roll_claim__guardian', 'parent__membership')
        self.rows = [Row(child, current_claim(child, section)) for child in children.annotate(
            has_id_form=Exists(FormRevision.objects.filter(child=OuterRef('pk'))),
        )]
        counts = Counter(row.claim.effective_roll for row in self.rows if row.claim)
        self.claim_forms = sum(counts.values())
        self.distinct_claims = len(counts)
        self.id_forms = sum(row.child.has_id_form for row in self.rows)
        self.rolls, self.gaps = [], []
        rows_input, exceptions = [], []
        for row in self.rows:
            child, claim = row.child, row.claim
            roll = claim.effective_roll if claim else None
            notes = []
            if claim:
                if counts[roll] > 1:
                    notes.append(f'Duplicate claim for roll {roll}')
                if roll != child.roll:
                    notes.append(f'Claimed roll {roll} differs from enrolled roll {child.roll}')
                if not 1 <= child.roll <= 9999:
                    notes.append('Enrolled roll is outside the rehearsal range')
                exceptions.extend(notes)
            row.issue = '; '.join(notes) if claim else 'No current verified claim'
            (self.gaps if row.issue else self.rolls).append(child.roll)
            rows_input.append((str(child.pk), child.roll, (claim.pk, claim.guardian_id, claim.revision,
                               claim.claimed_roll, claim.corrected_roll) if claim else None))
        self.exceptions = list(dict.fromkeys(exceptions))
        self.fingerprint = revision_for(section.pk, section.teacher_id, rows_input)
        self.revision = revision_for(self.fingerprint, self.approval.pk if self.approval else None)
        self.current = self.approval is not None and self.approval.fingerprint == self.fingerprint
        self.managed = bool(self.approval or self.claim_forms or RollClaim.objects.filter(section=section).exists())


def current_claim(child, section):
    claim = getattr(child, 'roll_claim', None)
    if claim is None or claim.section_id != section.pk or child.parent_id is None:
        return None
    guardian = claim.guardian
    member = getattr(child.parent, 'membership', None)
    if (guardian.school_id == section.school_id and guardian.child_id == child.pk and guardian.parent_id == child.parent_id
            and child.parent.is_active and member and member.active and member.school_id == section.school_id
            and member.role == 'parent'):
        return claim
    return None
