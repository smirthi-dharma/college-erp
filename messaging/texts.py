"""Local copies of the approved template bodies, used only to show a dry run and the report. Meta sends its own text."""
BODIES = {
    'en': ('Dear {1}, on {2} the following were marked absent: {3}. '
           'For any query please contact the college office. - {4}'),
    # Tamil wording is a draft: a native speaker must check it before it is submitted to Meta (open question Q8).
    'ta': ('அன்புள்ள {1}, {2} அன்று பின்வருபவர்கள் வருகை தரவில்லை எனப் பதிவாகியுள்ளது: {3}. '
           'ஏதேனும் விசாரணைக்கு கல்லூரி அலுவலகத்தைத் தொடர்பு கொள்ளவும். - {4}'),
}
# Fee reminder (docs/FEE_REMINDERS_ACCEPTANCE.md, F5): {1} guardian, {2} what each child owes, {3} college.
FEE_BODIES = {
    'en': 'Dear {1}, college fees are due: {2}. Please pay online using the link, or at the college office. - {3}',
    # Tamil wording is a draft: a native speaker must check it before it is submitted to Meta.
    'ta': 'அன்புள்ள {1}, கல்லூரிக் கட்டணம் செலுத்த வேண்டியுள்ளது: {2}. இணைப்பைப் பயன்படுத்தி இணையத்தில் அல்லது கல்லூரி அலுவலகத்தில் செலுத்தவும். - {3}',
}
FEE_OFFICE_BODIES = {
    'en': 'Dear {1}, college fees are due: {2}. Please pay at the college office. - {3}',
    'ta': 'அன்புள்ள {1}, கல்லூரிக் கட்டணம் செலுத்த வேண்டியுள்ளது: {2}. கல்லூரி அலுவலகத்தில் செலுத்தவும். - {3}',
}
# Marks alert (docs/MARKS_ALERTS_ACCEPTANCE.md, M5): {1} guardian, {2} each child's new marks, {3} college.
MARKS_BODIES = {
    'en': 'Dear {1}, new internal marks: {2}. For any query please contact the college. - {3}',
    # Tamil wording is a draft: a native speaker must check it before it is submitted to Meta.
    'ta': 'அன்புள்ள {1}, புதிய அக மதிப்பெண்கள்: {2}. ஏதேனும் விசாரணைக்கு கல்லூரியைத் தொடர்பு கொள்ளவும். - {3}',
}
MARKS_ABSENT = {'en': 'absent', 'ta': 'வரவில்லை'}
MARKS_CORRECTED = {'en': ' (corrected)', 'ta': ' (திருத்தப்பட்டது)'}
FEE_LINE = {
    'en': '{name}: Rs {amount} due on {date}',
    'ta': '{name}: ரூ {amount}, கடைசி நாள் {date}',
}
PAY_AT = {'en': ', pay at {url}', 'ta': ', செலுத்த: {url}'}
LINK_PLACEHOLDER = '[payment link]'

MORE = {
    'en': ' and {n} more, please contact the college',
    'ta': ' மேலும் {n} பேர், கல்லூரியைத் தொடர்பு கொள்ளவும்',
}
PERIOD = {'en': 'P{n}', 'ta': 'P{n}'}
STOP_WORDS = {'stop', 'unsubscribe', 'நிறுத்து', 'நிறுத்துக'}


def render(language, params, kind='absence'):
    text = {'fee_reminder': FEE_BODIES, 'fee_reminder_office': FEE_OFFICE_BODIES, 'marks_alert': MARKS_BODIES}.get(kind, BODIES)[language]
    for index, value in enumerate(params, start=1):
        text = text.replace('{%d}' % index, value)
    return text
