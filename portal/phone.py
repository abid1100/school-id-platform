"""School-provisioned Indian mobile numbers, DB-bound expiring SMS challenge."""
import base64, os, re, secrets
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac, constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import PhoneLogin


def deliver(phone, code):
    sid=os.environ.get('SCHOOL_SMS_ACCOUNT_SID',''); token=os.environ.get('SCHOOL_SMS_AUTH_TOKEN',''); sender=os.environ.get('SCHOOL_SMS_FROM','')
    if not re.fullmatch(r'AC[0-9a-fA-F]{32}',sid) or not token or not sender: raise ValueError('SMS not configured')
    data=urlencode({'To':phone,'From':sender,'Body':f'Your school sign-in code is {code}. It expires in 5 minutes. Do not share it.'}).encode()
    auth=base64.b64encode(f'{sid}:{token}'.encode()).decode()
    req=Request(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',data=data,headers={'Authorization':'Basic '+auth})
    with urlopen(req,timeout=5) as response:
        if response.status!=201: raise ValueError('SMS not accepted')


def active():
    return PhoneLogin.objects.filter(user__is_active=True,user__membership__active=True)

def digest(nonce,code): return salted_hmac('school:otp:v1',nonce+':'+code,algorithm='sha256').hexdigest()

@never_cache
@require_http_methods(['GET','POST'])
def start(request):
    if request.method=='GET': return render(request,'registration/phone.html')
    raw=request.POST.get('phone','').strip(); phone=raw if raw.startswith('+91') else '+91'+raw
    if not re.fullmatch(r'\+91[6-9][0-9]{9}',phone): return render(request,'registration/phone.html',{'error':'Enter a valid Indian mobile number.'})
    nonce=secrets.token_hex(24); code=f'{secrets.randbelow(1000000):06d}'; now=timezone.now(); send=False
    with transaction.atomic():
        rec=active().select_for_update().filter(phone=phone).first()
        if rec and (not rec.issued or (now-rec.issued).total_seconds()>=60):
            rec.nonce=nonce; rec.digest=digest(nonce,code);rec.attempts=0;rec.issued=now;rec.save();send=True
    if send:
        try: deliver(phone,code)
        except (ValueError,URLError,OSError): PhoneLogin.objects.filter(pk=rec.pk,nonce=nonce).update(digest='')
    if send or not request.session.get('otp_nonce') or request.session.get('otp_phone')!=phone:
        request.session['otp_nonce']=nonce; request.session['otp_phone']=phone
    return redirect('otp_code')

@never_cache
@require_http_methods(['GET','POST'])
def verify(request):
    if 'otp_nonce' not in request.session: return redirect('login')
    if request.method=='POST':
        user=None
        with transaction.atomic():
            rec=active().select_for_update().filter(phone=request.session.get('otp_phone'),nonce=request.session['otp_nonce']).first()
            if rec and rec.digest and rec.issued and (timezone.now()-rec.issued).total_seconds()<300 and rec.attempts<5:
                rec.attempts+=1
                if constant_time_compare(rec.digest,digest(rec.nonce,request.POST.get('code','')[:64])): user=rec.user;rec.digest=''
                rec.save(update_fields=['attempts','digest'])
        if user:
            del request.session['otp_nonce'],request.session['otp_phone'];login(request,user,backend='django.contrib.auth.backends.ModelBackend');return redirect('home')
    return render(request,'registration/phone.html',{'verify':True,'error':'Code not accepted. Check it or request a new one.' if request.method=='POST' else ''})
