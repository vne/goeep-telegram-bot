import logging
import os

PROJECT_ROOT = os.path.abspath(os.path.dirname(os.path.realpath(__file__)))

WEB_LISTEN_IP = str(os.environ.get("GOEEPBOT_WEB_LISTEN_IP", '127.0.0.1'))
WEB_LISTEN_PORT = int(os.environ.get("GOEEPBOT_WEB_LISTEN_PORT", 33355))

I18N_DIR = os.path.join(PROJECT_ROOT, 'i18n')

API_TOKEN = str(os.environ.get("GOEEPBOT_API_TOKEN","<your-telegram-api-token-here"))

LOGS = {
    "format": '%(asctime)-15s Goeep %(name)-25s %(levelname)-8s %(message)s',
    "level": int(os.environ.get("GOEEPBOT_LOG_LEVEL", logging.DEBUG)),
    "components": {
        "passlib": logging.INFO,
        "urllib3.connectionpool": logging.INFO,
        "telegram.bot": logging.INFO,
        "telegram.vendor": logging.INFO,
        "telegram.ext.updater": logging.INFO,
    },
    "debug_loop": bool(os.environ.get("GOEEPBOT_DEBUG_LOOP", False))
}

USER_DATABASE = os.path.join(PROJECT_ROOT, 'users.sqlite3')

SEND_URL_TEMPLATE = "http://%(host)s:%(port)s/send_message?from=%(sender)s&text=%(text)s"

try:
    from local_settings import *
except ImportError:
    pass
