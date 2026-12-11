from django.contrib.auth import get_user_model
from django.test import TestCase

from portal.models import Membership, School
from schooldesk.models import Child, Section


class CashDeskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name="School A")
        cls.other = School.objects.create(name="School B")
        cls.users = {}
        for name, role, school in [("p", "parent", cls.school), ("p2", "parent", cls.school),
                                   ("vp", "vp", cls.school), ("vp2", "vp", cls.other),
                                   ("fin", "finance", cls.school), ("fin2", "finance", cls.other)]:
            user = get_user_model().objects.create_user(username=name)
            Membership.objects.create(user=user, role=role, school=school)
            cls.users[name] = user
        cls.section = Section.objects.create(school=cls.school, name="A")
        cls.child = Child.objects.create(parent=cls.users["p"], school_name="Private Child", section=cls.section, roll=1)

    def login(self, name):
        self.client.force_login(self.users[name])

    def test_parent_opens_one_fixed_price_order(self):
        self.login("p")
        page = self.client.get("/orders/parent/")
        self.assertContains(page, "INR 45")
        self.assertTemplateUsed(page, "orders/parent.html")
        url = f"/orders/parent/{self.child.pk}/open/"
        for _ in range(2):
            self.assertRedirects(self.client.post(url, {"paid": True, "amount": 1}), "/orders/parent/")
        from .models import IDOrder
        self.assertEqual(IDOrder.objects.count(), 1)
        self.assertContains(self.client.get("/orders/parent/"), "Awaiting demo receipt")

    def test_receipt_replay_and_privacy(self):
        from .models import IDOrder
        order = IDOrder.objects.create(child=self.child, school=self.school)
        issue = f"/orders/vp/{order.pk}/issue/"
        self.login("vp")
        self.assertTemplateUsed(self.client.get("/orders/vp/"), "orders/vp.html")
        self.assertEqual(self.client.get(issue).status_code, 405)
        self.login("vp2")
        self.assertEqual(self.client.post(issue).status_code, 404)
        self.assertNotContains(self.client.get("/orders/vp/"), "Private Child")
        for name in ("p", "fin"):
            self.login(name)
            self.assertEqual(self.client.post(issue).status_code, 403)
        self.login("vp")
        self.assertRedirects(self.client.post(issue), "/orders/vp/")
        from .models import CashReceipt
        receipt = CashReceipt.objects.get()
        self.assertRedirects(self.client.post(issue), "/orders/vp/")
        self.assertEqual(CashReceipt.objects.get().pk, receipt.pk)
        self.login("p")
        self.assertContains(self.client.get("/orders/parent/"), str(receipt.pk))
        self.login("p2")
        self.assertNotContains(self.client.get("/orders/parent/"), str(receipt.pk))
        self.login("fin")
        ledger = self.client.get("/orders/finance/")
        self.assertTemplateUsed(ledger, "orders/finance.html")
        self.assertContains(ledger, str(receipt.pk))
        self.assertContains(ledger, "INR 45")
        for private in ("Private Child", str(self.child.pk)):
            self.assertNotContains(ledger, private)
        self.assertEqual(self.client.post("/orders/finance/").status_code, 405)
        self.login("fin2")
        self.assertNotContains(self.client.get("/orders/finance/"), str(receipt.pk))

    def test_open_requires_both_parent_link_and_school(self):
        self.login("p2")
        url = f"/orders/parent/{self.child.pk}/open/"
        self.assertEqual(self.client.post(url).status_code, 404)
        self.login("p")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.section.school = self.other
        self.section.save()
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertNotContains(self.client.get("/orders/parent/"), "Private Child")

