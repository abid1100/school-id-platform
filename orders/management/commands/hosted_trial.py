"""Explicit staging operator command; no public checkout route or live-mode path."""
import os
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from orders.hosted_trial import TrialError, start, reconcile
from orders.models import HostedTrial


def blockers(school):
    problems = []
    if os.getenv('IDCARD_HOSTED_TEST') != '1': problems.append('staging feature disabled')
    if not os.getenv('IDCARD_RZP_TEST_KEY_ID','').startswith('rzp_test_') or not os.getenv('IDCARD_RZP_TEST_KEY_SECRET'):
        problems.append('Razorpay test credentials not configured')
    if str(school) != os.getenv('IDCARD_RZP_TEST_SCHOOL_ID'): problems.append('school is not bound to the test merchant')
    if connection.vendor!='postgresql' or connection.settings_dict['NAME']!='idcard_checkout_staging':
        problems.append('not dedicated PostgreSQL database idcard_checkout_staging')
    if not problems:
        with connection.cursor() as cur:
            cur.execute("SELECT current_database(), shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()")
            if cur.fetchone()!=('idcard_checkout_staging','idcard-synthetic-hosted-test-only'):
                problems.append('database identity/opt-in marker not verified')
    return problems


class Command(BaseCommand):
    help = 'Operator-only hosted checkout trial on synthetic staging orders.'
    requires_system_checks = []

    def add_arguments(self,p):
        p.add_argument('action',choices=('check','create','fetch','inspect'))
        p.add_argument('--school',required=True,type=int)
        p.add_argument('--order',type=int)
        p.add_argument('--recover-link',help='Provider ID looked up by the already-persisted reference (fetch only)')
        p.add_argument('--show-url',action='store_true',help='Opt in to displaying a hosted checkout URL in a private terminal on fetch only')

    def handle(self,*args,**o):
        action = o['action']; school=o['school']; order=o['order']
        if action!='fetch' and (o['recover_link'] or o['show_url']): raise CommandError('Recovery/display only allowed on fetch.')
        if action!='check' and not order: raise CommandError('Specify --order.')
        reasons=blockers(school)
        if reasons: raise CommandError('; '.join(reasons))
        if action=='check': return 'Local staging configuration passed (provider authentication has not been tested).'
        if action=='inspect':
            trial=HostedTrial.objects.filter(order_id=order,school_id=school,order__school_id=school).first()
            if not trial: raise CommandError('No trial for this school and order.')
        else:
            from orders.razorpay_test import create_link, fetch_link
            response={}
            def read(pid):
                response.update(fetch_link(pid)); return response
            try:
                trial=start(school,order,create_link) if action=='create' else reconcile(school,order,read,o['recover_link'])
            except TrialError as exc:
                raise CommandError(str(exc)) from None
            if o['show_url']:
                if trial.state!='test_created': raise CommandError('Link is not open for checkout.')
                self.stdout.write(response['short_url'])
        return f'TEST ONLY: reference={trial.reference} state={trial.state}; no cash receipt or print permission issued.'
