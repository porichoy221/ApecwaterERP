from django import forms
from django.utils import timezone

from branches.models import Branch

ALL = ''


class ReportForm(forms.Form):
    branch = forms.ChoiceField(required=False)
    start = forms.DateField(label='From', widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label='To', widget=forms.DateInput(attrs={'type': 'date'}))
    group = forms.ChoiceField(label='Per', choices=[('day', 'Day'), ('month', 'Month'), ('year', 'Year')],
                              required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.visible = Branch.objects.visible_to(user)
        self.fields['branch'].choices = [(ALL, 'All my branches' if not user.is_owner else 'All branches')] + [
            (str(b.pk), b.name) for b in self.visible]

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get('start'), cleaned.get('end')
        if start and end and start > end:
            raise forms.ValidationError('"From" must be on or before "To".')
        return cleaned

    def branches(self):
        value = self.cleaned_data.get('branch')
        return self.visible.filter(pk=value) if value else self.visible

    def all_branches(self):
        return not self.cleaned_data.get('branch')


def default_period():
    today = timezone.localdate()
    return {'start': today.replace(day=1), 'end': today, 'group': 'day', 'branch': ALL}


def parse(request, user):
    """The form bound to the query string, or to this month by default."""
    data = request.GET if 'start' in request.GET else default_period()
    form = ReportForm(data, user=user)
    return form, form.is_valid()
