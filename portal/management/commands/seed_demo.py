from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from portal.models import School, Membership
from portal.access import LANDINGS

class Command(BaseCommand):
    help = 'Seed fictional schools and users only. New users cannot log in until changepassword is run.'

    @transaction.atomic
    def handle(self, **options):
        from schooldesk.demo import seed as school_seed
        from operations.demo import seed as work_seed
        for prefix in ('north','south'):
            school, _ = School.objects.get_or_create(name='Rehearsal ' + prefix.title())
            users = {}
            for role in LANDINGS:
                username = f'{prefix}.{role}'
                user = get_user_model().objects.filter(username=username).first()
                if user is None:
                    user = get_user_model().objects.create_user(username=username, password=None)
                    Membership.objects.create(user=user, school=school, role=role)
                elif not Membership.objects.filter(user=user,school=school,role=role).exists():
                    raise CommandError(f'Refusing to reuse unrelated account {username}')
                users[role] = user
            school_seed(school, users)
            work_seed(school, users)
        self.stdout.write('Synthetic records ready. Example: manage.py changepassword north.vp')
