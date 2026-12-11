import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ('schooldesk', '0002_child_form_version_guardianlink'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='RosterApproval',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fingerprint', models.CharField(max_length=64)),
                ('rolls', models.JSONField()),
                ('gaps', models.JSONField()),
                ('exceptions', models.JSONField()),
                ('note', models.CharField(blank=True, max_length=400)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('approved_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('section', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='roster_approvals', to='schooldesk.section')),
            ],
        ),
        migrations.CreateModel(
            name='RollClaim',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('claimed_roll', models.PositiveIntegerField()),
                ('corrected_roll', models.PositiveIntegerField(null=True)),
                ('revision', models.PositiveBigIntegerField(default=1)),
                ('child', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='roll_claim', to='schooldesk.child')),
                ('corrected_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('guardian', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='schooldesk.guardianlink')),
                ('section', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='schooldesk.section')),
            ],
            options={'constraints': [
                models.CheckConstraint(condition=models.Q(claimed_roll__range=(1, 9999)), name='roster_valid_claim_roll'),
                models.CheckConstraint(condition=(models.Q(corrected_roll__isnull=True, corrected_by__isnull=True) |
                                                  models.Q(corrected_roll__isnull=False, corrected_roll__range=(1, 9999), corrected_by__isnull=False)),
                                       name='roster_valid_correction'),
            ]},
        ),
    ]
