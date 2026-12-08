"""Log logins and failed logins (AUDIT_LOGGING.md: users and access)."""

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from .services import record


def _ip(request):
    """The visitor's address. Behind Nginx it comes from X-Real-IP."""
    if request is None:
        return None
    if settings.BEHIND_PROXY and request.META.get('HTTP_X_REAL_IP'):
        return request.META['HTTP_X_REAL_IP']
    return request.META.get('REMOTE_ADDR')


@receiver(user_logged_in)
def logged_in(sender, request, user, **kwargs):
    record(user=user, action='user.login', branch=user.branch, description=user.username, ip_address=_ip(request))


@receiver(user_login_failed)
def login_failed(sender, credentials, request=None, **kwargs):
    # Only the username is kept, never the password.
    record(user=None, action='user.login_failed', description=str(credentials.get('username', ''))[:150],
           ip_address=_ip(request))
