from django import forms
from .models import Assignment, Handoff, Review, SupportCase


class ReviewForm(forms.Form):
    assignment = forms.ModelChoiceField(queryset=Assignment.objects.none())
    result = forms.ChoiceField(label='Record outcome')

    def __init__(self, *args, jobs, lane, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assignment'].queryset = jobs
        self.fields['result'].choices = Review.CAPTURE if lane == 'photographer' else Review.PROOF


class CollectionForm(forms.Form):
    units = forms.IntegerField(min_value=1, max_value=100000, label='Declared demo units')


class FinanceForm(forms.Form):
    handoff = forms.ModelChoiceField(queryset=Handoff.objects.none(), label='Pending envelope')
    counted = forms.IntegerField(min_value=0, max_value=100000, label='Independently counted demo units')


class SupportForm(forms.ModelForm):
    class Meta:
        model = SupportCase
        fields = ['category', 'priority']
