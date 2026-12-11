from django import forms


class SelectionForm(forms.Form):
    """Studio selection carries only an opaque roll and opaque frame identity.

    The photo digest is never taken from the browser: it must already be part of
    the stored synthetic manifest, and a legacy unhashed frame cannot be selected.
    """

    roll = forms.IntegerField(min_value=1, max_value=9999)
    frame_id = forms.CharField(max_length=64)