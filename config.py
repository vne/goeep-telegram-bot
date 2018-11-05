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

# for sync to work 2 parameters are mandatory:
# 1) credentials file
# 2) Telegram ID
# Token is created from credentials if absent. Database file can be the default one.
# GOOGLE_CONTACTS = {
#     # "database": str(os.environ.get("GOEEPBOT_GCONTACTS_DATABASE", "contacts.sqlite3")),
#     "credentials_dir": str(os.environ.get("GOEEPBOT_GCONTACTS_CREDENTIALS_DIR", os.path.join(PROJECT_ROOT, "contacts"))),
#     "accounts": [
#         {
#             # "credentials": str(os.environ.get("GOEEPBOT_GCONTACTS_CREDENTIALS", os.path.join(PROJECT_ROOT, 'gapi_credentials.json'))),
#             # "token": str(os.environ.get("GOEEPBOT_GCONTACTS_TOKEN", os.path.join(PROJECT_ROOT, 'gapi_token.json'))),
#             "telegram_id": str(os.environ.get("GOEEPBOT_GCONTACTS_TELEGRAM_ID", None)), # must be set to a real Telegram ID value
#         },
#         {
#             "credentials": str(os.environ.get("GOEEPBOT_GCONTACTS_CREDENTIALS_2", os.path.join(PROJECT_ROOT, 'gapi_credentials.2.json'))),
#             "telegram_id": str(os.environ.get("GOEEPBOT_GCONTACTS_TELEGRAM_ID_2", None)), # must be set to a real Telegram ID value
#         },
#     ]
# }

try:
    from local_settings import *
except ImportError:
    pass
