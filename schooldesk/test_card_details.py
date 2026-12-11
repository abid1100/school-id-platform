from django.test import TestCase
from django.core.management import call_command
from .models import Child

class Details(TestCase):
    def test_fields_survive_reopen(self):
        call_command('seed_demo',verbosity=0); c=Child.objects.filter(parent__username='north.parent').first(); self.client.force_login(c.parent); url=f'/school/parent/{c.pk}/'
        data=dict(version=c.form_version,printed_name='Example',guardian_name='Sample Guardian',address='Sample Lane');self.client.post(url,data);page=self.client.get(url);self.assertContains(page,'Sample Guardian');self.assertContains(page,'Sample Lane');self.assertContains(page,c.section.name)
