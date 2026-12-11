from django import forms
from django.contrib.auth import get_user_model
from .models import Section


class SectionForm(forms.Form):
    name = forms.CharField(label='Section name', max_length=60)


class TeacherForm(forms.Form):
    section = forms.ModelChoiceField(queryset=Section.objects.none(), label='Unassigned section')

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['section'].queryset = Section.objects.filter(school=school, teacher__isnull=True)


class RollForm(forms.Form):
    roll = forms.IntegerField(min_value=1, max_value=9999, label='Roll number')
    school_name = forms.CharField(max_length=100, label='Name on school record')


def active_parents(school):
    return get_user_model().objects.filter(is_active=True, membership__active=True,
                                           membership__school=school, membership__role='parent')


class GuardianForm(forms.Form):
    parent = forms.ModelChoiceField(queryset=get_user_model().objects.none(), label='Named parent account',
                                    error_messages={'invalid_choice': 'Choose an active parent account at this school.'})
    verified = forms.BooleanField(label='I privately verified this guardian for this child and confirmed their named account.',
                                  error_messages={'required': 'Complete the private guardian check before linking this account.'})

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parent'].queryset = active_parents(school).order_by('username')


class ParentForm(forms.Form):
    version = forms.IntegerField(min_value=0, max_value=9223372036854775807, widget=forms.HiddenInput,
                                 error_messages={'required': 'Reopen the current form before saving.',
                                                 'invalid': 'Reopen the current form before saving.'})
    printed_name = forms.CharField(max_length=100, label='Name to print on the ID')
    guardian_name = forms.CharField(max_length=100, required=False, label='Guardian name')
    address = forms.CharField(max_length=300, required=False, label='Address', widget=forms.Textarea(attrs={'rows':2}))
    id_consent = forms.BooleanField(required=False, label='I agree to ID portrait capture and printing for this child.')
