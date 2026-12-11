import json
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from operations.models import Assignment
from portal.models import Membership, School
from schooldesk.models import Child, GuardianLink, Section, TeacherRequest

from .models import CaptureEvent, Manifest, ShootScope, ShootSession


def url(name, *args):
    return reverse(f'shoot:{name}', args=args)


class ShootTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Synthetic North')
        cls.other = School.objects.create(name='Synthetic South')
        cls.users = {}
        for key, school, role in [
            ('ops', cls.school, 'ops'), ('vp', cls.school, 'vp'), ('teacher', cls.school, 'teacher'),
            ('capture', cls.school, 'photographer'), ('studio', cls.school, 'studio'),
            ('parent', cls.school, 'parent'),
            ('peer_capture', cls.school, 'photographer'), ('peer_teacher', cls.school, 'teacher'),
            ('peer_studio', cls.school, 'studio'), ('other_capture', cls.other, 'photographer'),
            ('other_studio', cls.other, 'studio'), ('other_teacher', cls.other, 'teacher'),
            ('other_parent', cls.other, 'parent'), ('other_vp', cls.other, 'vp'),
        ]:
            user = get_user_model().objects.create_user(username=key)
            Membership.objects.create(user=user, school=school, role=role)
            cls.users[key] = user
        cls.section = Section.objects.create(school=cls.school, teacher=cls.users['teacher'], name='Rehearsal <9A>')
        cls.foreign_section = Section.objects.create(school=cls.other, teacher=cls.users['other_teacher'], name='South only')
        cls.pending_section = Section.objects.create(school=cls.school, name='Pending')
        TeacherRequest.objects.create(section=cls.pending_section, teacher=cls.users['teacher'])
        for roll in (1, 2, 4, 5, 7):
            Child.objects.create(section=cls.section, roll=roll, school_name='Synthetic private name')
        cls.capture = cls.job(cls.school, 'capture', 'photographer')
        cls.studio = cls.job(cls.school, 'studio', 'studio')
        cls.foreign_capture = cls.job(cls.other, 'other_capture', 'photographer')
        cls.foreign_studio = cls.job(cls.other, 'other_studio', 'studio')

    @classmethod
    def job(cls, school, key, lane):
        return Assignment.objects.create(school=school, assignee=cls.users[key], lane=lane, code=key)

    def visit(self, user, target, data=None, client=None):
        client = self.client if client is None else client
        client.force_login(self.users[user])
        return client.get(target) if data is None else client.post(target, data)

    def bind(self, **overrides):
        data = dict(section=self.section.pk, capture_assignment=self.capture.pk, studio_assignment=self.studio.pk)
        return self.visit('ops', url('scope_list'), dict(data, **overrides))

    def prepare(self, scope=None, **overrides):
        if scope is None:
            self.assertEqual(self.bind().status_code, 302)
            scope = ShootScope.objects.get()
        data = dict(roster_source='class', confirmed_count=5, confirmed='on')
        return self.visit('teacher', url('prepare', scope.pk), dict(data, **overrides))

    def tap(self, session, action, ms, roll=None, token=None, revision=None):
        session.refresh_from_db()
        data = dict(action=action, token=str(token or uuid4()), revision=session.revision if revision is None else revision)
        if roll is not None:
            data['roll'] = roll
        with patch('shoot.capture.clock_ms', return_value=ms):
            return self.visit('capture', url('tap', session.pk), data)

    def upload(self, session, content, fmt='csv', **kwargs):
        return self.visit('studio', url('studio_session', session.pk),
                          dict(format=fmt, manifest=SimpleUploadedFile(f'synthetic.{fmt}', content)), **kwargs)

    def test_selection_rejects_wrong_roll_without_writing(self):
        self.prepare(); session=ShootSession.objects.get()
        for action,ms,roll in [('start',500,None),('in_process',2000,1),('done',8000,1),('end',10000,None)]:
            self.assertEqual(self.tap(session,action,ms,roll).status_code,302)
        row={'id':'frame-001','time_ms':4000,'set':1,'sha256':'a'*64}
        data={'schema':'studio.review.v1','session':session.pk,'frames':[row]}
        self.assertEqual(self.upload(session,json.dumps(data).encode(),'json').status_code,302)
        from printjobs.models import PortraitSelection
        m=Manifest.objects.get(); path=reverse('printjobs:select',args=[m.pk]); post={'roll':2,'frame':'frame-001'}
        self.assertEqual(self.visit('studio',path,post).status_code,409)
        self.assertFalse(PortraitSelection.objects.exists())
        post['roll']=1
        for who in ('other_studio','peer_studio'):
            self.assertEqual(self.visit(who,path,post).status_code,404)
        for _ in range(2):self.assertEqual(self.visit('studio',path,post).status_code,302)
        selected=PortraitSelection.objects.get();self.assertEqual(selected.child.roll,1)
        self.assertEqual(selected.photo_sha256,row['sha256']);self.assertEqual(selected.manifest_id,m.pk)

    def test_session_bound_sface_handoff(self):
        self.prepare();session=ShootSession.objects.get()
        for action,ms,roll in [('start',500,None),('in_process',2000,1),('done',8000,1),('end',10000,None)]:
            self.assertEqual(self.tap(session,action,ms,roll).status_code,302)
        rows=[{'id':'frame-001','set':1,'time_ms':4000},{'id':'frame-002','set':2,'time_ms':5000}]
        def body(pk): return json.dumps({'schema':'studio.review.v1','session':pk,'frames':rows}).encode()
        self.assertEqual(self.upload(session,body(session.pk+1),'json').status_code,400)
        response=self.upload(session,body(session.pk),'json');self.assertEqual(response.status_code,302)
        rec=Manifest.objects.get();self.assertEqual(rec.frames,rows);self.assertTrue(all(x['conflict'] for x in rec.result['reviewed_sets']))
        self.assertContains(self.visit('studio',response.url),'Needs manual review');self.assertEqual(self.visit('other_studio',response.url).status_code,404)

    def test_desks_and_scope_cannot_be_guessed_or_crossed(self):
        for role, desk, target in [('teacher', '/school/teacher/', 'teacher_list'), ('ops', '/work/ops/', 'scope_list'),
                                   ('capture', '/work/photographer/', 'capture_list'), ('studio', '/work/studio/', 'studio_list')]:
            self.assertContains(self.visit(role, desk), url(target))
        self.client.logout()
        self.assertEqual(self.client.get(url('capture_list')).status_code, 302)
        for override in [dict(section=self.foreign_section.pk), dict(section=self.pending_section.pk),
                         dict(capture_assignment=self.foreign_capture.pk), dict(studio_assignment=self.foreign_studio.pk),
                         dict(studio_assignment=self.capture.pk)]:
            self.assertEqual(self.bind(**override).status_code, 400)
        self.assertFalse(ShootScope.objects.exists())
        self.assertEqual(self.prepare().status_code, 302)
        scope, session = ShootScope.objects.get(), ShootSession.objects.get()
        self.assertEqual(self.visit('peer_teacher', url('prepare', scope.pk), {}).status_code, 404)
        self.assertEqual(self.visit('teacher', url('capture_session', session.pk)).status_code, 403)
        for key in ('peer_capture', 'other_capture'):
            self.assertEqual(self.visit(key, url('capture_session', session.pk)).status_code, 404)
            self.assertEqual(self.visit(key, url('tap', session.pk), {}).status_code, 404)
        for key in ('peer_studio', 'other_studio'):
            self.assertEqual(self.visit(key, url('studio_session', session.pk)).status_code, 404)
            self.assertEqual(self.visit(key, url('studio_session', session.pk), {}).status_code, 404)
        self.assertContains(self.visit('capture', url('capture_session', session.pk)), 'Rehearsal &lt;9A&gt;')
        self.assertNotContains(self.visit('capture', url('capture_session', session.pk)), 'Synthetic private name')
        Membership.objects.filter(user=self.users['teacher']).update(active=False)
        self.assertEqual(self.visit('studio', url('studio_session', session.pk)).status_code, 404)
        self.assertEqual(self.visit('capture', url('tap', session.pk), {}).status_code, 404)

    def test_preparation_requires_confirmation_and_snapshots_rolls(self):
        self.assertEqual(self.bind().status_code, 302)
        scope = ShootScope.objects.get()
        for override in [dict(confirmed_count=4), dict(confirmed=''), dict(roster_source='synthetic', synthetic_rolls='4,4', confirmed_count=2)]:
            self.assertEqual(self.prepare(scope, **override).status_code, 400)
        self.assertFalse(ShootSession.objects.exists())
        self.assertEqual(self.prepare(scope, roster_source='synthetic', synthetic_rolls='8, 2, 11', confirmed_count=3).status_code, 302)
        session = ShootSession.objects.get()
        self.assertEqual(session.roster, [8, 2, 11])
        self.assertEqual(session.roster_source, 'synthetic')
        self.assertEqual(self.prepare(scope).status_code, 409)
        self.assertEqual(ShootSession.objects.count(), 1)

    def test_capture_retry_stale_tabs_overlap_and_close(self):
        self.assertEqual(self.prepare().status_code, 302)
        session = ShootSession.objects.get()
        token = uuid4()
        self.assertEqual(self.client.get(url('tap', session.pk)).status_code, 403)
        self.assertEqual(self.tap(session, 'in_process', 1000, 1).status_code, 409)
        self.assertEqual(self.tap(session, 'start', 1000, token=token, revision=0).status_code, 302)
        self.assertEqual(self.tap(session, 'start', 5000, token=token, revision=0).status_code, 302)
        self.assertEqual(self.tap(session, 'in_process', 1100, 1, token=token, revision=0).status_code, 409)
        self.assertEqual(self.tap(session, 'in_process', 1100, 1, token=token).status_code, 409)
        self.assertEqual(self.tap(session, 'in_process', 1100, 1).status_code, 302)
        for action, roll in [('in_process', 2), ('done', 2), ('absent', 2), ('in_process', 3), ('end', None)]:
            self.assertEqual(self.tap(session, action, 1200, roll).status_code, 409)
        self.assertEqual(self.tap(session, 'done', 1200, 1, revision=1).status_code, 409)
        self.assertEqual(self.tap(session, 'done', 1200, 1).status_code, 302)
        self.assertEqual(self.tap(session, 'end', 1300).status_code, 302)
        self.assertEqual(self.tap(session, 'absent', 1400, 2).status_code, 409)
        self.assertEqual(list(CaptureEvent.objects.values_list('action', 'time_ms')), [
            ('start', 1000), ('in_process', 1100), ('done', 1200), ('end', 1300)])
        session.refresh_from_db()
        self.assertEqual((session.revision, session.active_roll, session.ended_ms), (4, None, 1300))
        self.assertEqual(self.client.get(url('tap', session.pk)).status_code, 405)

    def test_integration_matches_only_current_windows_and_never_shifts_rolls(self):
        self.assertEqual(self.prepare().status_code, 302)
        session = ShootSession.objects.get()
        Child.objects.create(section=self.section, roll=9, school_name='Late private synthetic record')
        self.assertEqual(session.roster, [1, 2, 4, 5, 7])
        content = (b'id,time_ms\nold,1150\ngap,1250\nnext,1550\nboundary,1600\n'
                   b'retake,1850\nunknown,\n')
        self.assertEqual(self.upload(session, content).status_code, 409)
        events = [('start', 1000, None), ('in_process', 1100, 1), ('done', 1200, 1),
                  ('absent', 1300, 2), ('retake', 1400, 1), ('in_process', 1500, 4),
                  ('done', 1600, 4), ('in_process', 1700, 1), ('retake', 1750, 1),
                  ('in_process', 1800, 1), ('done', 1900, 1), ('in_process', 2000, 5),
                  ('done', 2100, 5), ('end', 2200, None)]
        for action, ms, roll in events:
            self.assertEqual(self.tap(session, action, ms, roll).status_code, 302)
        result = self.upload(session, content)
        self.assertEqual(result.status_code, 302)
        upload = Manifest.objects.get()
        self.assertEqual(self.upload(session, content).url, result.url)
        self.assertEqual(Manifest.objects.count(), 1)
        rows = upload.result['rows']
        self.assertEqual([(row['roll'], row['frames'], row['state']) for row in rows], [
            (1, ['retake'], 'done'), (2, [], 'absent'), (4, ['next'], 'done'), (5, [], 'done'), (7, [], 'unlogged')])
        self.assertEqual({item['id']: item['reason'] for item in upload.result['holds']}, {
            'old': 'outside_window', 'gap': 'outside_window', 'boundary': 'uncertain_boundary', 'unknown': 'missing_time'})
        page = self.client.get(result.url)
        for text in ('Candidate IDs', 'not confirmed identity', 'Hold: no candidate frames', 'Hold: missing tablet event', 'boundary'):
            self.assertContains(page, text)
        self.assertEqual(self.visit('peer_studio', result.url).status_code, 404)
        self.assertEqual(self.visit('other_studio', result.url).status_code, 404)
        self.assertEqual(self.prepare(session.scope, confirmed_count=6).status_code, 302)
        next_session = ShootSession.objects.latest('pk')
        self.assertEqual(self.tap(next_session, 'start', 3000).status_code, 302)
        self.assertEqual(self.tap(next_session, 'end', 3500).status_code, 302)
        self.assertEqual(self.visit('studio', url('report', next_session.pk, upload.pk)).status_code, 404)

    def test_manifest_validation_size_csrf_and_clock_rollback_fail_closed(self):
        self.assertEqual(self.prepare().status_code, 302)
        session = ShootSession.objects.get()
        for action, ms, roll in [('start', 1000, None), ('in_process', 1100, 1), ('done', 1200, 1), ('end', 1150, None)]:
            self.assertEqual(self.tap(session, action, ms, roll).status_code, 302)
        for fmt, data in [
            ('csv', b'id,time_ms\n../secret,123\n'), ('csv', b'id,time_ms\nx,123,extra\n'),
            ('csv', b'id,time_ms\nx,1\nx,2\n'), ('json', b'[{"id":"x","time_ms":true}]'),
            ('json', b'[{"id":"x","time_ms":5,"school":1}]'),
            ('json', b'[{"id":"x","time_ms":3,"time_ms":4}]'),
        ]:
            with self.subTest(fmt=fmt, data=data):
                self.assertEqual(self.upload(session, data, fmt).status_code, 400)
        self.assertEqual(self.upload(session, b'x' * 50000).status_code, 413)
        csrf = Client(enforce_csrf_checks=True)
        self.assertEqual(self.upload(session, b'[]', 'json', client=csrf).status_code, 403)
        self.assertFalse(Manifest.objects.exists())
        payload = json.dumps([{'id': 'inside', 'time_ms': 1150}, {'id': 'unknown'}]).encode()
        self.assertEqual(self.upload(session, payload, 'json').status_code, 302)
        result = Manifest.objects.get().result
        self.assertTrue(result['clock_uncertain'])
        self.assertEqual(result['rows'][0]['frames'], [])
        self.assertEqual({h['id'] for h in result['holds']}, {'inside', 'unknown'})

    def test_rendered_tablet_and_manifest_forms_with_csrf(self):
        self.assertEqual(self.bind().status_code, 302)
        scope = ShootScope.objects.get()
        self.assertContains(self.visit('teacher', url('teacher_list')), url('prepare', scope.pk))
        self.assertContains(self.visit('teacher', url('prepare', scope.pk)), '1, 2, 4, 5, 7')
        self.assertEqual(self.prepare(scope).status_code, 302)
        session = ShootSession.objects.get()
        capture_url = url('capture_session', session.pk)
        studio_url = url('studio_session', session.pk)
        client = Client(enforce_csrf_checks=True)
        self.assertContains(self.visit('capture', url('capture_list'), client=client), capture_url)

        def tap_rendered(action, at, roll=None):
            page = client.get(capture_url)
            control = (page.context['head'] if roll is None else
                       next(button for row in page.context['rows'] if row['roll'] == roll
                            for button in row['actions'] if button['value'] == action))
            self.assertContains(page, f'name="token" value="{control["token"]}"')
            self.assertContains(page, f'name="action" value="{action}"')
            data = dict(revision=page.context['session'].revision, action=action, token=control['token'])
            if roll is not None:
                data['roll'] = roll
            with patch('shoot.capture.clock_ms', return_value=at):
                result = client.post(url('tap', session.pk), data, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
            self.assertRedirects(result, capture_url, fetch_redirect_response=False)

        for action, at, roll in [('start', 1000, None), ('in_process', 1100, 1), ('done', 1300, 1), ('end', 1400, None)]:
            tap_rendered(action, at, roll)
        self.assertContains(self.visit('studio', url('studio_list'), client=client), studio_url)
        page = client.get(studio_url)
        self.assertContains(page, 'multipart/form-data')
        self.assertContains(page, '1100 to 1300 ms')
        response = client.post(studio_url, {
            'format': 'csv', 'manifest': SimpleUploadedFile('demo.csv', b'id,time_ms\nrehearsal-A,1200\n'),
        }, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value, follow=True)
        self.assertContains(response, 'rehearsal-A')
        self.assertContains(response, 'Timestamp candidates only')

    def test_synthetic_photo_folder_to_assigned_studio(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from studio_import.example import write_example
        from studio_import.test_import import invoke

        self.assertEqual(self.prepare().status_code, 302)
        session = ShootSession.objects.get()
        for action, at, roll in [('start', 1000, None), ('in_process', 1100, 4), ('done', 1300, 4), ('end', 1400, None)]:
            self.assertEqual(self.tap(session, action, at, roll).status_code, 302)
        with TemporaryDirectory(prefix='synthetic-shoot-') as tmp:
            write_example(Path(tmp))
            cli = invoke('--correction-ms', '0', tmp)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        target = url('studio_session', session.pk)
        csrf = Client(enforce_csrf_checks=True)
        self.visit('studio', target, client=csrf)
        page = csrf.post(target, {'format': 'json', 'manifest': SimpleUploadedFile('synthetic.json', cli.stdout)},
                         HTTP_X_CSRFTOKEN=csrf.cookies['csrftoken'].value, follow=True)
        self.assertContains(page, 'Nothing is approved for printing or release')
        self.assertNotContains(page, '<img')
        record = Manifest.objects.get(session=session)
        self.assertEqual([(r['roll'], r['frames']) for r in record.result['rows']],
                         [(1, []), (2, []), (4, ['synthetic-001', 'synthetic-002']), (5, []), (7, [])])
        self.assertEqual(record.result['holds'], [{'id': 'synthetic-003', 'reason': 'uncertain_boundary'},
                                                  {'id': 'synthetic-004', 'reason': 'missing_time'}])
        self.assertEqual(self.visit('other_studio', url('report', session.pk, record.pk)).status_code, 404)

    def test_saved_parent_teacher_correction_absence_retake_and_replay(self):
        """End-to-end rehearsal, including the state left by each actual HTTP write."""
        parent = self.users['parent']
        self.one = Child.objects.create(section=self.section, roll=8, school_name='Synthetic parent one', parent=parent)
        self.two = Child.objects.create(section=self.section, roll=9, school_name='Synthetic parent two', parent=parent)
        for child in (self.one, self.two):
            GuardianLink.objects.create(child=child, parent=parent, school=self.school, verified_by=self.users['vp'])

        # Both family claims use roll 1: neither pupil is relabelled by the duplicate.
        for child in (self.one, self.two):
            target = reverse('roster:claim', args=[child.pk])
            page = self.visit('parent', target)
            revision = page.context['form']['revision'].value()
            self.assertRedirects(self.visit('parent', target, {'roll': 1, 'revision': revision}), target)
        review = reverse('roster:section', args=[self.section.pk])
        self.assertContains(self.visit('teacher', review), 'Duplicate claim for roll 1')
        for child, roll in ((self.one, 8), (self.two, 9)):
            correction = reverse('roster:correct', args=[self.section.pk, child.pk])
            page = self.visit('teacher', correction)
            self.assertRedirects(self.visit('teacher', correction, {
                'roll': roll, 'revision': page.context['form']['revision'].value(),
            }), review)
        page = self.visit('teacher', review)
        self.assertEqual(page.context['state'].rolls, [8, 9])
        self.assertRedirects(self.visit('teacher', review, {
            'confirm': 'on', 'note': 'Hold unclaimed synthetic rolls 1, 2, 4, 5 and 7.',
            'revision': page.context['form']['revision'].value(),
        }), review)
        self.assertEqual(self.visit('peer_teacher', review, {}).status_code, 404)
        self.assertEqual(self.bind().status_code, 302)
        scope = ShootScope.objects.get()
        page = self.visit('teacher', url('prepare', scope.pk))
        revision = page.context['form']['roster_revision'].value()
        self.assertEqual(self.prepare(scope, confirmed_count=2, roster_revision=revision).status_code, 302)
        session = ShootSession.objects.get()
        self.assertEqual(session.roster, [8, 9])
        self.assertEqual(session.roster_source, 'class')

        events = [('start', 1000, None), ('in_process', 1100, 8), ('done', 1200, 8),
                  ('retake', 1250, 8), ('in_process', 1300, 8), ('done', 1400, 8),
                  ('absent', 1500, 9), ('end', 1700, None)]
        for action, at, roll in events:
            self.assertEqual(self.tap(session, action, at, roll).status_code, 302)
        session.refresh_from_db()
        self.assertIsNotNone(session.ended_ms)
        self.assertEqual(session.events.count(), len(events))
        self.assertEqual(self.tap(session, 'end', 1800).status_code, 409)
        self.assertEqual(session.events.count(), len(events))

        content = b'id,time_ms\nretake,1350\nold,1150\nedge,1300\nunknown,\n'
        target = url('studio_session', session.pk)
        first = self.upload(session, content)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(self.upload(session, content).url, first.url)
        same_records = json.dumps([{'id': 'retake', 'time_ms': 1350}, {'id': 'old', 'time_ms': 1150},
                                   {'id': 'edge', 'time_ms': 1300}, {'id': 'unknown', 'time_ms': None}])
        self.assertEqual(self.upload(session, same_records.encode(), 'json').url, first.url)
        self.assertEqual(Manifest.objects.count(), 1)
        saved = Manifest.objects.get()
        self.assertEqual([(row['roll'], row['frames'], row['state']) for row in saved.result['rows']], [
            (8, ['retake'], 'done'), (9, [], 'absent')])
        self.assertEqual(saved.result['holds'], [
            {'id': 'old', 'reason': 'outside_window'}, {'id': 'edge', 'reason': 'uncertain_boundary'},
            {'id': 'unknown', 'reason': 'missing_time'}])
        self.assertEqual(self.visit('other_studio', target, {
            'format': 'csv', 'manifest': SimpleUploadedFile('foreign.csv', content),
        }).status_code, 404)
        self.assertEqual(Manifest.objects.count(), 1)
        self.client.force_login(self.users['studio'])
        page = self.client.get(first.url)
        self.assertContains(page, 'Nothing is approved for printing or release')
        self.assertNotContains(page, '<img')
        self.assertNotContains(page, 'Synthetic parent one')
