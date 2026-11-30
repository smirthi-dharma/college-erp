"""Razorpay, with the current college's own keys (docs/FEES_DESIGN_NOTES.md: money never passes through us).

There is no platform key anywhere: `credentials()` reads the keys from the current college's encrypted `CollegeSecret`
rows and raises `NotConfigured` when they are missing, so a payment can only ever go to the college whose page it is.
Every call goes through `_http`, which tests replace.
"""
import hashlib
import hmac
import logging
from dataclasses import dataclass

import requests
from django.conf import settings

from messaging.models import CollegeSecret

logger = logging.getLogger(__name__)

API = 'https://api.razorpay.com/v1'
TIMEOUT = 15
KEY_ID, KEY_SECRET, WEBHOOK_SECRET = 'razorpay_key_id', 'razorpay_key_secret', 'razorpay_webhook_secret'
TEST, LIVE = 'test', 'live'


class RazorpayError(Exception):
    """Razorpay refused or could not be reached; the message is safe to show (never contains a key)."""


class NotConfigured(RazorpayError):
    pass


@dataclass(frozen=True)
class Credentials:
    key_id: str
    key_secret: str
    webhook_secret: str = ''

    @property
    def mode(self):
        return mode_of(self.key_id)


def mode_of(key_id):
    if key_id.startswith('rzp_test_'):
        return TEST
    if key_id.startswith('rzp_live_'):
        return LIVE
    return ''


def allowed_mode():
    """'test' on development and staging, 'live' only where RAZORPAY_MODE=live is set (production). D14."""
    return LIVE if getattr(settings, 'RAZORPAY_MODE', TEST) == LIVE else TEST


def credentials(require_webhook=False):
    key_id, key_secret = CollegeSecret.get(KEY_ID), CollegeSecret.get(KEY_SECRET)
    if not key_id or not key_secret:
        raise NotConfigured('Online payment is not set up for this college yet.')
    if mode_of(key_id) != allowed_mode():
        raise NotConfigured('The saved Razorpay keys are %s keys, but this server only accepts %s keys.'
                            % (mode_of(key_id) or 'unknown', allowed_mode()))
    webhook = CollegeSecret.get(WEBHOOK_SECRET) or ''
    if require_webhook and not webhook:
        raise NotConfigured('The Razorpay webhook secret is not set.')
    return Credentials(key_id, key_secret, webhook)


def configured():
    try:
        credentials()
    except NotConfigured:
        return False
    return True


def _http(method, path, creds, json=None, params=None):  # pragma: no cover - needs the network; tests replace it
    try:
        response = requests.request(method, API + path, auth=(creds.key_id, creds.key_secret), json=json, params=params,
                                    timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise RazorpayError('Could not reach Razorpay (%s). Try again in a minute.' % exc.__class__.__name__) from None
    try:
        data = response.json()
    except ValueError:
        data = {}
    return response.status_code, data


def _call(method, path, creds=None, json=None, params=None):
    creds = creds or credentials()
    status, data = _http(method, path, creds, json=json, params=params)
    if status >= 400:
        description = ((data or {}).get('error') or {}).get('description') or 'HTTP %s' % status
        raise RazorpayError('Razorpay said: %s' % str(description)[:200])
    return data


def check_keys(key_id, key_secret):
    """One harmless authenticated call (list one order). Returns None when the keys work, else a message."""
    try:
        _call('GET', '/orders', Credentials(key_id, key_secret), params={'count': 1})
    except RazorpayError as error:
        return str(error)
    return None


def create_order(amount, receipt, notes):
    return _call('POST', '/orders', json={'amount': amount, 'currency': 'INR', 'receipt': receipt[:40], 'notes': notes})


def fetch_payment(payment_id):
    return _call('GET', '/payments/%s' % payment_id)


def list_payments(start, end, limit=2000):
    """Payments created between two Unix times, at most `limit` (Razorpay pages by 100)."""
    items, skip = [], 0
    while skip < limit:
        page = _call('GET', '/payments', params={'from': start, 'to': end, 'count': 100, 'skip': skip}).get('items', [])
        items.extend(page)
        if len(page) < 100:
            break
        skip += 100
    return items


def checkout_signature_ok(order_id, payment_id, signature, creds):
    expected = hmac.new(creds.key_secret.encode(), ('%s|%s' % (order_id, payment_id)).encode(), hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def webhook_signature_ok(body, signature, creds):
    if not creds.webhook_secret or not signature:
        return False  # fail closed
    expected = hmac.new(creds.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def save_keys(key_id, key_secret, webhook_secret):
    CollegeSecret.put(KEY_ID, key_id)
    CollegeSecret.put(KEY_SECRET, key_secret)
    if webhook_secret:
        CollegeSecret.put(WEBHOOK_SECRET, webhook_secret)


def shown():
    """What the settings page may show: mode and last four characters, never a secret."""
    rows = {s.name: s for s in CollegeSecret.objects.filter(name__in=(KEY_ID, KEY_SECRET, WEBHOOK_SECRET))}
    key_id = CollegeSecret.get(KEY_ID) or ''
    return {'mode': mode_of(key_id), 'key_id_last4': rows[KEY_ID].last4 if KEY_ID in rows else '',
            'secret_last4': rows[KEY_SECRET].last4 if KEY_SECRET in rows else '',
            'webhook_last4': rows[WEBHOOK_SECRET].last4 if WEBHOOK_SECRET in rows else ''}
