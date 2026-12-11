import re

from django import forms

from operations.models import Assignment
from schooldesk.models import Section

from .models import CaptureEvent, ShootSession
from .scope import current_assignments, current_sections

MAX_ROLLS = 100
MAX_ROLL = 9999


class ScopeForm(forms.Form):
    section = forms.ModelChoiceField(queryset=Section.objects.none())
    capture_assignment = forms.ModelChoiceField(queryset=Assignment.objects.none())
    studio_assignment = forms.ModelChoiceField(queryset=Assignment.objects.none())

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['section'].queryset = current_sections(school)
        self.fields['capture_assignment'].queryset = current_assignments(school, 'photographer').order_by('code')
        self.fields['studio_assignment'].queryset = current_assignments(school, 'studio').order_by('code')


class PrepareForm(forms.Form):
    roster_source = forms.ChoiceField(choices=ShootSession.RosterSource.choices, initial=ShootSession.RosterSource.CLASS)
    roster_revision = forms.CharField(required=False, max_length=64, widget=forms.HiddenInput)
    synthetic_rolls = forms.CharField(required=False, max_length=600, label='Synthetic rolls in order (comma-separated)',
                                      help_text='Leave blank to use the displayed demo class rolls.')
    confirmed_count = forms.IntegerField(min_value=1, max_value=MAX_ROLLS, label='Confirmed roll count')
    confirmed = forms.BooleanField(label='I confirm this roll list and count are for synthetic rehearsal only. No real pupils or photos.')

    def __init__(self, *args, class_rolls, class_revision, require_revision, **kwargs):
        super().__init__(*args, **kwargs)
        self.class_rolls = class_rolls
        self.class_revision = class_revision
        self.require_revision = require_revision
        self.stale_class = False

    def clean(self):
        data = super().clean()
        if data.get('roster_source') == ShootSession.RosterSource.SYNTHETIC:
            parts = [part.strip() for part in data.get('synthetic_rolls', '').split(',')]
            if len(parts) > MAX_ROLLS or any(not re.fullmatch(r'[1-9][0-9]{0,3}', part) for part in parts):
                self.add_error('synthetic_rolls', 'Enter 1–100 roll numbers from 1 to 9999, separated by commas.')
                return data
            roster = [int(part) for part in parts]
            if len(set(roster)) != len(roster):
                self.add_error('synthetic_rolls', 'Each roll must appear only once.')
                return data
        elif data.get('roster_source') == ShootSession.RosterSource.CLASS:
            revision = data.get('roster_revision')
            if (self.class_rolls is None or
                    ((self.require_revision or revision) and revision != self.class_revision)):
                self.stale_class = True
                self.add_error(None, 'A current class roster is required. Reopen this page and review its approval status.')
                return data
            if data.get('synthetic_rolls'):
                self.add_error('synthetic_rolls', 'Leave this blank when confirming the demo class rolls.')
            roster = self.class_rolls
            if not 1 <= len(roster) <= MAX_ROLLS or any(not 1 <= roll <= MAX_ROLL for roll in roster):
                self.add_error('roster_source', 'The existing roll list is empty, out of range, or too large. Choose explicit synthetic rolls.')
                return data
        else:
            return data
        if data.get('confirmed_count') != len(roster):
            self.add_error('confirmed_count', 'The confirmed count must match the selected roster.')
        data['roster'] = roster
        return data


class TapForm(forms.Form):
    action = forms.ChoiceField(choices=CaptureEvent.Action.choices)
    roll = forms.IntegerField(required=False, min_value=1, max_value=MAX_ROLL)
    token = forms.UUIDField()
    revision = forms.IntegerField(min_value=0, max_value=2147483646)

    def clean(self):
        data = super().clean()
        action, roll = data.get('action'), data.get('roll')
        if action and ((action in (CaptureEvent.Action.START, CaptureEvent.Action.END)) != (roll is None)):
            self.add_error('roll', 'Choose a roll only for roll actions.')
        return data


class ManifestForm(forms.Form):
    format = forms.ChoiceField(choices=(('csv', 'CSV'), ('json', 'JSON')))
    manifest = forms.FileField(label='Synthetic manifest file')
