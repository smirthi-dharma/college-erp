from django import forms

from academics.models import SubjectOffering

from .models import Classroom, TimetableSlot


class TimetableSlotForm(forms.ModelForm):
    class Meta:
        model = TimetableSlot
        fields = ['offering', 'weekday', 'period', 'start_time', 'end_time', 'room']
        widgets = {
            'start_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'end_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['offering'].queryset = SubjectOffering.objects.select_related(
            'subject', 'section__batch__programme', 'term', 'faculty__admin'
        ).order_by('-term__start_date', 'section__batch__programme__code', 'section__name', 'subject__code')
        self.fields['offering'].label_from_instance = lambda offering: (
            f'{offering.subject.code} · {offering.section} · {offering.term.name} · {offering.faculty}'
        )
        self.fields['room'].queryset = Classroom.objects.all()
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class ClassroomForm(forms.ModelForm):
    class Meta:
        model = Classroom
        fields = ['name', 'kind', 'capacity']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
