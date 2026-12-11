"""NAAC formats as configuration (docs/NAAC_ACCEPTANCE.md). A new NAAC format is a new Framework here, never a change to
the counting in services.py. Titles are our own short wording, not NAAC's text.

Each metric turns the `facts` of a year into a Value: the text shown, and what to type first when it cannot be worked out.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from .models import YearFigure
from .services import percent

ERP, TYPED, BOTH = 'ERP', 'Typed by the college', 'ERP and typed by the college'


@dataclass(frozen=True)
class Value:
    text: str
    missing: str = ''  # "enter X first" when a typed figure is needed


@dataclass(frozen=True)
class Metric:
    code: str
    title: str
    source: str
    how: str
    value: object  # facts -> Value


@dataclass(frozen=True)
class Framework:
    key: str
    name: str
    metrics: list = field(default_factory=list)


def _label(code):
    return dict(YearFigure.CODES)[code]


def _need(code):
    return Value('not entered', 'Enter "%s" first.' % _label(code))


def _rupees(paise):
    return 'Rs %s' % format(Decimal(paise) / 100, ',.2f')


def _count(key):
    return lambda f: Value(str(f[key]))


def _typed(code):
    def value(f):
        figure = f['figures'].get(code)
        return _need(code) if figure is None else Value(str(figure))
    return value


def _share(part_key, code, whole_key=None):
    """A counted part against a typed figure, or against another count when whole_key is given."""
    def value(f):
        part = f[part_key]
        if whole_key:
            whole = f[whole_key]
        else:
            whole = f['figures'].get(code)
            if whole is None:
                return _need(code)
        result = percent(part, whole)
        return Value('%s of %s (%s%%)' % (part, whole, result) if result is not None else '%s of %s' % (part, whole))
    return value


def _ratio(f):
    if not f['teachers']:
        return Value('no teachers recorded')
    return Value('%s : 1 (%s students, %s teachers)' % ((Decimal(f['students']) / f['teachers']).quantize(Decimal('0.01')),
                                                       f['students'], f['teachers']))


def _phd(f):
    phd = f['figures'].get(YearFigure.PHD_TEACHERS)
    if phd is None:
        return _need(YearFigure.PHD_TEACHERS)
    result = percent(phd, f['teachers'])
    return Value('%s of %s (%s%%)' % (phd, f['teachers'], result if result is not None else '-'))


def _experience(f):
    years = f['figures'].get(YearFigure.TEACHING_YEARS)
    if years is None:
        return _need(YearFigure.TEACHING_YEARS)
    if not f['teachers']:
        return Value('no teachers recorded')
    return Value('%s years on average (%s years, %s teachers)' % ((Decimal(years) / f['teachers']).quantize(Decimal('0.01')),
                                                                  years, f['teachers']))


def _attainment(f):
    return Value('%s class(es) and %s outgoing batch(es): see the attainment sheets of the download' % (f['classes'], f['outgoing_batches']))


def _scholarship(group):
    def value(f):
        students, paise = f['scholarships'][group]
        share = percent(students, f['students'])
        return Value('%s student(s), %s%s' % (students, _rupees(paise), ' (%s%% of students)' % share if share is not None else ''))
    return value


def _egov(f):
    areas, answer = f['egovernance']
    used = [name for name, on in areas.items() if on]
    return Value('%s%s' % (answer, ': ' + ', '.join(used) if used else ''))


RAF_AQAR_AFFILIATED_UG = Framework(
    key='raf-aqar-affiliated-ug',
    name='NAAC Revised Accreditation Framework, AQAR for affiliated / constituent UG colleges',
    metrics=[
        Metric('EP 1.1', 'Programmes offered in the year', ERP, 'Programmes with at least one class in a term of the year.', _count('programmes')),
        Metric('EP 1.2', 'Courses taught across all programmes', ERP, 'Distinct subjects with a class in the year.', _count('courses')),
        Metric('EP 2.1', 'Students in the year', ERP, 'Distinct students enrolled in a class of the year, unless withdrawn before it began.', _count('students')),
        Metric('EP 2.2', 'Outgoing (final-year) students', ERP, 'Students of batches whose programme ends in the year.', _count('outgoing')),
        Metric('EP 3.1', 'Full-time teachers', ERP, 'Active teacher logins (the ERP does not record part-time or guest status).', _count('teachers')),
        Metric('EP 3.2', 'Sanctioned teaching posts', TYPED, 'Typed by the college admin for the year.', _typed(YearFigure.SANCTIONED_POSTS)),
        Metric('1.2.1', 'Programmes with an elective course system', ERP, 'Programmes with at least one elective class in the year.',
               _share('elective_programmes', None, 'programmes')),
        Metric('2.1.1', 'Students admitted against sanctioned seats', BOTH, 'Students of batches that started this year, against the typed sanctioned seats.',
               _share('admitted', YearFigure.SANCTIONED_SEATS)),
        Metric('2.2.2', 'Student : full-time teacher ratio', ERP, 'EP 2.1 divided by EP 3.1.', _ratio),
        Metric('2.4.1', 'Full-time teachers against sanctioned posts', BOTH, 'EP 3.1 against the typed sanctioned posts.',
               _share('teachers', YearFigure.SANCTIONED_POSTS)),
        Metric('2.4.2', 'Full-time teachers with a PhD', BOTH, 'Typed count against EP 3.1.', _phd),
        Metric('2.4.3', 'Average teaching experience in this college', BOTH, 'Typed total years divided by EP 3.1.', _experience),
        Metric('2.6.1', 'Courses with course outcomes stated', ERP, 'Courses of the year with at least one CO in the ERP.',
               _share('courses_with_cos', None, 'courses')),
        Metric('2.6.2', 'Attainment of COs, POs and PSOs', ERP, 'Worked out live with each regulation\'s current rule, as on the CO-PO pages.', _attainment),
        Metric('5.1.1', 'Students with government scholarships', ERP, 'Approved concessions with reason "Government scholarship", ledger entries in the year.',
               _scholarship('government')),
        Metric('5.1.2', 'Students with the college\'s own scholarships or freeships', ERP, 'Approved concessions with any other reason, ledger entries in the year.',
               _scholarship('college')),
        Metric('6.2.3', 'Areas of e-governance in use', ERP, 'An area counts when the ERP holds that year\'s records of it.', _egov),
    ])

FRAMEWORKS = {RAF_AQAR_AFFILIATED_UG.key: RAF_AQAR_AFFILIATED_UG}
CURRENT = RAF_AQAR_AFFILIATED_UG


def summary(facts, framework=CURRENT):
    return [(metric, metric.value(facts)) for metric in framework.metrics]
