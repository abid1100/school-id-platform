from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase

from portal.models import School
from schooldesk.models import Child, Section


@skipUnless(connection.vendor == 'postgresql', 'requires independent PostgreSQL transactions')
class ConcurrentEnrollmentTests(TransactionTestCase):
    def test_same_roll_in_same_section_can_commit_only_once(self):
        section = Section.objects.create(school=School.objects.create(name='Test school'), name='A')
        ready = Barrier(2, timeout=10)

        def enroll(name):
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL statement_timeout = '10s'")
                    ready.wait()
                    Child.objects.create(section_id=section.pk, roll=1, school_name=name)
                return 'committed'
            except IntegrityError as exc:
                return exc.__cause__.diag.constraint_name
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(enroll, ['Student A', 'Student B']))
        self.assertCountEqual(outcomes, ['committed', 'desk_section_roll'])
        self.assertEqual(Child.objects.filter(section=section, roll=1).count(), 1)
