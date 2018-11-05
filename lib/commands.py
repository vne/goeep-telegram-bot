import config
import gettext
import logging
import requests
import phonenumbers
from urllib.parse import quote, urlencode
from telegram import ParseMode, InlineKeyboardButton, InlineKeyboardMarkup
import telegram.error
import os

import lib.users as users
import lib.contacts as contacts

log = logging.getLogger('goeep.cmd')
gettext.bindtextdomain('goeep', config.I18N_DIR)
gettext.textdomain('goeep')
_ = gettext.gettext

STATE_MAIN = 0
STATE_SYNC_START = 1
STATE_SYNC_AUTH = 2
STATE_SYNC_FIN = 3

def start(bot, update):
    update.message.reply_text(_("""
Welcome to Goeep bot!\n
Use /register <core-id> <2-char-country-code> <ip-address>:<port> <username> <password> command to add a Goeep core
Use /unregister <core-id> to unregister a Goeep core
Use /info to show Goeep core info

You can have multiple Goeep cores registered.

Registration example:
/register my-goip FR 8.8.8.8 44444 username password
/unregister my-goip

To send an SMS message use the following syntax:
<core-id> <telephone-number>[,<telephone-number>...] <message>
If you have only one Goeep core registered, <core-id> can be omitted.
Example (core-id=vodafone):
vodafone +441234567890 hello, how are you?

Optionally, you can set up synchronization with contacts in your Google account (address book). To do that, you'll need to create credentials with read access to Google People API. Use the following link to start (you must be logged in to the proper Google account first): https://console.developers.google.com/flows/enableapi?apiid=people.googleapis.com&credential=client_key

If you're a first-time user, you'll need to create a new project, then create credentials for People API (choose Other UI in question "Where will you be calling the API from", and "User data" in question "What data will you be accessing"), then click "Create OAuth client ID", and enter arbitrary name for the product. Finally, you'll get a "Download" button. Click it and download a small text file somewhere on your machine.

Now you can set up contacts synchronization. Open the downloaded file in any text editor and copy all its contents. Then use /sync_contacts bot command. It will ask for the contents of the credentials file. Paste what you've just copied and submit. In return, you'll get an authorization link. Click it. You'll be sent to Google and asked whether you'd like to allow access to this bot. If you permit it, you'll get a final access code, which you should copy and send to the bot. If everything's done properly, you'll see a message "OK, contacts were synchronized" and some statistics.
That's it. Now you'll see contact's name each time a phone number of the incoming SMS message has a match. If you have multiple address book entries with the same phone number, one of them will be used.
        """))

def register(bot, update, args):
    if len(args) != 7:
        update.message.reply_text(_("Wrong syntax, please, use /start or /help to get help"))
        return
    did = str(args[0])
    country = str(args[1]).upper()[:2]
    phone = str(args[2])
    ip = str(args[3])
    try:
        port = int(args[4])
    except ValueError:
        update.message.reply_text(_("Port must be integer, use /start or /help to get help"))
        return
    username = args[5]
    password = args[6]
    tgid = update.message.from_user.id
    users.store.add_user(did, country, phone, ip, port, username, password, tgid)
    update.message.reply_text(_(f"Goeep core {did} was successfully registered at {ip}:{port} (user {username})"))

def unregister(bot, update, args):
    if len(args) != 1:
        update.message.reply_text(_("Wrong syntax, please, use /start or /help to get help"))
        return
    did = str(args[0])
    tgid = update.message.from_user.id
    users.store.remove_user(did, tgid)
    update.message.reply_text(_(f"Goeep core {did} was unregistered successfuly"))

def info(bot, update, args):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return
    msg = ""
    for reg in regs:
        log.debug('reg ' + str(reg))
        msg += _(f"Goeep core '{reg['id']}' (country {reg['country']}, phone {reg['phone']}) at {reg['ip']}:{reg['port']}, username {reg['username']}\n")
    update.message.reply_text(_(f"You have {len(regs)} Goeep cores registered\n") + msg)

def send_message(bot, update):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return
    chunks = update.message.text.split(' ')
    device = None
    if len(regs) == 1:
        device = regs[0]
        if chunks[0] != device['id']:
            chunks = [device['id']] + chunks
    else:
        for reg in regs:
            log.debug(f"  comparing {reg['id']} with {chunks[0]}")
            if reg['id'] == chunks[0]:
                device = reg
                break
    log.debug(f'device is {device!r}')
    if device is None:
        update.message.reply_text(_(f"Can't find the Goeep core requested") + " ({chunks[0]})")
        return

    in_numbers = chunks[1].split(',')
    numbers = []
    bad_numbers = []
    for number in in_numbers:
        try:
            x = phonenumbers.parse(number, device['country'])
            if phonenumbers.is_valid_number(x):
                numbers.append(phonenumbers.format_number(x, phonenumbers.PhoneNumberFormat.E164))
        except phonenumbers.phonenumberutil.NumberParseException as e:
            log.warning(f"Error parsing phone number '{number}': {e}")
            bad_numbers.append(number)
            continue

    if len(numbers) < len(in_numbers):
        msg = _(f"Couldn't recognize the following phone numbers neither as international nor as belonging to country {device['country']}:\n")
        for n in bad_numbers:
            msg += n + "\n"
        msg += "Please, check the destination number(s) and/or the Goeep core id if you're specifying it explicitly."
        update.message.reply_text(msg)
        return

    text = ' '.join(chunks[2:])
    log.debug(f"message: device {device['id']} to {numbers}: text={text}")

    msg = {
        "host": quote(str(device['ip'])),
        "port": quote(str(device['port'])),
        "sender": quote(str(device['phone'])),
        "username": quote(str(device['username'])),
        "device": quote(str(device['id'])),
        "text": quote(str(text)),
    }
    url = config.SEND_URL_TEMPLATE % msg
    for number in numbers:
        url += f'&to={quote(number)}'
    log.debug(f"GET: {url}")
    res = requests.get(url, auth=(device['username'], device['password']))
    if res.status_code == 200:
        update.message.reply_text(_(f"Message sent."))
        log.debug(f"Message successfully sent (HTTP status code: {res.status_code})")
    else:
        update.message.reply_text(_(f"There was an error sending message ({res.status_code}:{res.text})"))
        log.debug(f"Error sending message ({res.status_code}:{res.text})")


def sync_start(bot, update, args):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return
    update.message.reply_text(_("Please, send in the contents of the credentials file you've obtained for People API from Google API console"))
    return STATE_SYNC_START

def sync_auth(bot, update):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return
    authurl = contacts.store.setup_sync_step1(update.message.text, tgid)
    update.message.reply_text(_("Please use the following URL to authorize bot to sync with your address book: %s. Once you get the code, please send it as a reply." % authurl))
    return STATE_SYNC_AUTH

def sync_fin(bot, update):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return

    msg = contacts.store.setup_sync_step2(update.message.text, tgid)
    update.message.reply_text(msg)

    return STATE_MAIN

def sync_stop(bot, update, args):
    tgid = update.message.from_user.id
    regs = users.store.get_by_id(tgid)
    if regs is None or len(regs) == 0:
        update.message.reply_text(_("You have no Goeep cores registered"))
        return

    contacts.store.stop_sync(tgid)

    update.message.reply_text(_("Contacts synchronization was stopped, access credentials were removed from the database. To start syncing again, use /sync_contacts command."))




def should_send_reply(bot, update):
    if update.message.chat.type == 'private':
        return True
    else:
        match = re.match(r'^/(?:((?:\S*?){bot_name})|((?:\S*)@(?:\S*))|(\S*))'.format(bot_name=bot.name),
                         update.message.text)
        if match:
            if match.groups()[0] or match.groups()[2]:
                return True
    return False

def unknown_command(bot, update):
    log.debug('unknown_command: enter')
    if should_send_reply(bot, update):
        update.message.reply_text(
            _("Unknown command. Try /start or /help to see list of commands."),
        )
        log.debug('unknown_command: returning main menu')
        # return menu.state.main
    else:
        log.debug('unknown_command: I should not send reply to unknown command')


def unknown_text(bot, update):
    log.debug('unknown_text: enter')
    if should_send_reply(bot, update):
        update.message.reply_text(
            _(
                "Sorry, I don't quite understand what you are talking about. Please, type /start to begin a conversation."),
        )
        log.debug('unknown_text: returning main menu')
        # return menu.state.main
    else:
        log.debug('unknown_text: I should not send reply to unknown text')
