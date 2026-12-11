from django.db import models

from django.conf import settings

class School(models.Model):
    name = models.CharField(max_length=120, unique=True)
    def __str__(self): return self.name

class Membership(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    school = models.ForeignKey(School, on_delete=models.PROTECT)
    role = models.CharField(max_length=20, choices=[(r,r) for r in ('vp','teacher','parent','photographer','collector','studio','finance','ops')])
    active = models.BooleanField(default=True)

class PhoneLogin(models.Model):
    # Provision privately after school verification; never self-link by name or roll.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    phone = models.CharField(max_length=16, unique=True)
    digest = models.CharField(max_length=64, blank=True)
    nonce = models.CharField(max_length=64, blank=True)
    issued = models.DateTimeField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)


