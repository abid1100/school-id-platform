from django import forms


def revision_field():
    return forms.RegexField(r'\A[0-9a-f]{64}\Z', max_length=64, widget=forms.HiddenInput)


class ClaimForm(forms.Form):
    revision = revision_field()
    roll = forms.IntegerField(min_value=1, max_value=9999, label='Claimed roll')


class ApprovalForm(forms.Form):
    revision = revision_field()
    confirm = forms.BooleanField(label='I reviewed the listed rolls, gaps and exceptions for synthetic rehearsal only.')
    note = forms.CharField(required=False, max_length=400, label='Gap / exception decision (required if any are listed)',
                           widget=forms.Textarea(attrs={'rows': 2}), help_text='Do not enter real pupil information.')
