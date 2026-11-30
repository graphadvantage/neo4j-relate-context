"""Host OS account identity; hostnames are connection metadata."""
import os


def os_username():
    # Resolve the account through the OS, not inherited USER/LOGNAME values.
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except ImportError:
        import getpass
        return getpass.getuser()


def client_username():
    if os.environ.get('RELATE_TAP_MANAGED_AURA') == '1':
        forwarded = os.environ.get('RELATE_TAP_CLIENT_USERNAME', '').strip()
        if not forwarded:
            raise ValueError('Host OS username must be forwarded by the Docker launcher')
        username = forwarded
    else:
        username = os_username()
    if username.casefold() == 'root':
        raise ValueError('root cannot be a context owner; supply the host OS username')
    return username


def os_user_id(username):
    return 'os-user:' + username
