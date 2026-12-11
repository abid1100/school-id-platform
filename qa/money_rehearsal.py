"""Synthetic cash rehearsal. From the project root:

    .venv/Scripts/python.exe -B qa/money_rehearsal.py

No server, payment provider, or disk database is needed.
"""
import os
import secrets
import sys
from pathlib import Path

from django.test import Client, TestCase
from django.test.html import parse_html
from django.urls import reverse


def elements(node, tag):
    for child in node.children:
        if not isinstance(child, str):
            if child.name == tag:
                yield child
            yield from elements(child, tag)


def cash_sandbox(event, args):
    # Installed only in the standalone QA process, before Django setup/migrations.
    if event == 'sqlite3.connect' and args[0] not in (
        ':memory:', 'file:memorydb_default?mode=memory&cache=shared',
    ):
        raise RuntimeError('Rehearsal refused a non-memory database')
    if event in ('socket.connect', 'socket.sendto', 'socket.getaddrinfo'):
        raise RuntimeError('Rehearsal refused network access')


class SyntheticCashRehearsal(TestCase):
    def page(self, client, url, template):
        response = client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, f'orders/{template}.html')
        return parse_html(response.content.decode(response.charset))

    def post_redirect(self, client, action, destination):
        self.assertRedirects(client.post(action), destination, status_code=302,
                             fetch_redirect_response=False)

    def test_synthetic_cash(self):
        from django.contrib.auth import get_user_model
        from django.db import connection
        from orders.models import CashReceipt, IDOrder
        from portal.models import Membership, School
        from schooldesk.models import Child, Section

        self.assertEqual(connection.vendor, 'sqlite')
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA database_list')
            self.assertIn(('main', ''), [(name, path) for _, name, path in cursor.fetchall()],
                          'SQLite main database is not in memory')

        def actor(school, role):
            user = get_user_model().objects.create_user(username=f'qa-{school.pk}-{role}')
            Membership.objects.create(user=user, school=school, role=role)
            client = Client()
            client.force_login(user)
            return user, client

        def pupil(school, parent, name):
            section = Section.objects.create(school=school, name='Synthetic 9A')
            return Child.objects.create(section=section, roll=1, school_name=name, parent=parent)

        school = School.objects.create(name='Money Synthetic School')
        other = School.objects.create(name='Money Other School')
        parent, family = actor(school, 'parent')
        vp, desk = actor(school, 'vp')
        _, finance = actor(school, 'finance')
        other_parent, other_family = actor(other, 'parent')
        other_vp, other_desk = actor(other, 'vp')
        child = pupil(school, parent, 'Synthetic pupil')
        decoy = pupil(other, other_parent, 'Other pupil')
        history_url, desk_url, ledger_url = (reverse(f'orders:{name}') for name in ('parent', 'vp', 'finance'))

        # A real second order AND receipt: an unscoped ledger/history would leak rows.
        self.post_redirect(other_family, reverse('orders:open', args=[decoy.pk]), history_url)
        foreign = IDOrder.objects.get(child=decoy, school=other)
        self.post_redirect(other_desk, reverse('orders:issue', args=[foreign.pk]), desk_url)
        decoy_receipt = CashReceipt.objects.get(order=foreign, issued_by=other_vp)

        open_url = reverse('orders:open', args=[child.pk])
        self.post_redirect(family, open_url, history_url)
        order = IDOrder.objects.get(child=child, school=school)
        self.assertEqual(order.price_inr, 45)
        self.post_redirect(family, open_url, history_url)
        self.assertEqual(list(IDOrder.objects.filter(child=child).values_list(
            'pk', 'school_id', 'opened_at', 'price_inr')), [(order.pk, school.pk, order.opened_at, 45)])

        issue_url = reverse('orders:issue', args=[order.pk])
        desk_page = self.page(desk, desk_url, 'vp')
        article, = elements(desk_page, 'article')
        self.assertEqual([h.children for h in elements(article, 'h2')],
                         [[f'Order #{order.pk} · {child.school_name}']])
        form, = elements(article, 'form')
        self.assertEqual(dict(form.attributes).get('action'), issue_url)
        self.assertEqual(dict(form.attributes).get('method'), 'post')
        self.assertNotIn(decoy.school_name, str(desk_page))

        # Reject the foreign VP while this order is still unpaid, not just after replay.
        self.assertEqual(other_desk.post(issue_url).status_code, 404)
        self.assertFalse(CashReceipt.objects.filter(order=order).exists())
        self.post_redirect(desk, issue_url, desk_url)
        receipt = CashReceipt.objects.get(order=order, issued_by=vp)
        self.post_redirect(desk, issue_url, desk_url)
        self.assertEqual(list(CashReceipt.objects.filter(order=order).values_list(
            'pk', 'issued_by_id', 'issued_at')), [(receipt.pk, vp.pk, receipt.issued_at)])
        self.assertEqual(set(CashReceipt.objects.values_list('pk', flat=True)), {receipt.pk, decoy_receipt.pk})

        history = self.page(family, history_url, 'parent')
        article, = elements(history, 'article')
        self.assertEqual([h.children for h in elements(article, 'h3')], [[child.school_name]])
        paragraphs = [p.children for p in elements(article, 'p')]
        self.assertRegex(paragraphs[0][0], rf'^Order #{order.pk} · Opened .+ · INR 45$')
        self.assertRegex(paragraphs[1][0], rf'^Demo cash recorded · Receipt {receipt.pk} · .+$')
        self.assertNotIn(decoy.school_name, str(history))
        self.assertNotIn(str(decoy_receipt.pk), str(history))

        ledger = self.page(finance, ledger_url, 'finance')
        table, = elements(ledger, 'table')
        self.assertEqual([h.children for h in elements(table, 'th')],
                         [['Receipt'], ['Order'], ['Issued'], ['Demo amount']])
        body, = elements(table, 'tbody')
        row, = elements(body, 'tr')
        receipt_cell, order_cell, issued_cell, amount_cell = (td.children for td in elements(row, 'td'))
        self.assertEqual((receipt_cell, order_cell, amount_cell),
                         ([str(receipt.pk)], [f'#{order.pk}'], ['INR 45']))
        self.assertTrue(issued_cell and issued_cell[0].strip(), 'missing issuance time')
        self.assertNotIn(str(decoy_receipt.pk), str(ledger))
        self.assertEqual(finance.get(history_url).status_code, 403)


def main():
    sys.addaudithook(cash_sandbox)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', DJANGO_SECRET_KEY=secrets.token_urlsafe(48))
    import django
    from django.conf import settings
    from django.test.runner import DiscoverRunner

    settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:',
                                      'TEST': {'NAME': ':memory:'}}}
    django.setup()
    failures = DiscoverRunner(verbosity=1, interactive=False).run_tests(['__main__.SyntheticCashRehearsal'])
    print('MONEY REHEARSAL RESULT:', 'FAILED' if failures else 'PASS (isolated in-memory SQLite)')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
