#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import hashlib
import asyncio
import time
import sys
from telegram.ext import Updater, CommandHandler, MessageHandler, Filters, \
    ConversationHandler, RegexHandler, CallbackQueryHandler
import telegram.error

import lib.commands as commands
import lib.users as users
import lib.contacts as contacts
import lib.http_server as http_server

try:
    import config
except ImportError:
    print("Missing config.py configuration file")
    sys.exit(1)

log = logging.getLogger('goeep.bot')

if hasattr(config, 'LOGS'):
    logconfig = {
        "level": config.LOGS.get('level', logging.INFO),
        "format": config.LOGS.get('format', None),
        "filename": config.LOGS.get('filename', None),
        "filemode": config.LOGS.get('filemode', None),
        "datefmt": config.LOGS.get('datefmt', None)
    }
    logging.basicConfig(**logconfig)
    if 'components' in config.LOGS:
        for c in config.LOGS['components']:
            logging.getLogger(c).setLevel(config.LOGS['components'][c])

class GoeepBot(object):
    def __init__(self, name, cf):
        self.name = name
        self.cf = cf
        self.updater = Updater(self.cf.API_TOKEN)
        self.setup_handlers()
        users.store.init_db()
        if hasattr(self.cf, 'GOOGLE_CONTACTS'):
            contacts.store.init_db()
            contacts.store.sync()

    def setup_handlers(self):
        self.updater.dispatcher.add_error_handler(self.error_handler())

        conv_handler = ConversationHandler(
            entry_points=[
                CommandHandler("start", commands.start),
                CommandHandler("register", commands.register, pass_args=True),
                CommandHandler("unregister", commands.unregister, pass_args=True),
                CommandHandler("info", commands.info, pass_args=True),
                MessageHandler(Filters.all, commands.send_message),
                MessageHandler(Filters.command, commands.unknown_command),
                MessageHandler(Filters.text, commands.unknown_text),
            ],
            states={
            },
            fallbacks=[
                MessageHandler(Filters.command, commands.unknown_command),
                MessageHandler(Filters.text, commands.unknown_text),
            ]
        )

        self.updater.dispatcher.add_handler(conv_handler)

    def error_handler(self):
        def error_handler(bot, update, err):
            log.warning('Update "%s" caused error "%s"' % (update, err))
        return error_handler

    def start(self):
        if hasattr(self.cf, 'WEBHOOK'):
            if 'url' not in self.cf.WEBHOOK:
                raise Exception("GoeepBot: WEBHOOK.url is not set")
            if 'port' not in self.cf.WEBHOOK:
                raise Exception("GoeepBot: WEBHOOK.port is not set")
            if 'token_url' not in self.cf.WEBHOOK:
                raise Exception("GoeepBot: WEBHOOK.token_url is not set")
            log.info('starting Goeep bot (webhook %(url)s:%(port)d, token url %(token_url)s)' % self.WEBHOOK)
            self.updater.start_webhook(
                port=self.WEBHOOK.get('port'),
                url_path=self.WEBHOOK.get('token_url'))
            self.updater.bot.set_webhook(url=self.WEBHOOK.get('url'))
        else:
            log.info('starting Goeep bot polling')
            self.updater.start_polling()

        log.debug('starting HTTP listener')
        try:
            loop = asyncio.get_event_loop()
            loop.set_debug(self.cf.LOGS.get('debug_loop', False))
            asyncio.ensure_future(self.start_async())
            loop.run_forever()
        except KeyboardInterrupt:
            print("\nExiting...")
            loop.close()

    def receive_sms_message(self, msg):
        log.debug("got an SMS message")
        devs = users.store.get_by_phone(msg['dest'])
        if devs is None or len(devs) == 0:
            log.error(f"Couldn't find a registered Goeep core for phone number {msg['dest']}")
            return False, "not registered"
        log.info(f"Got {len(devs)} registered device(s) for destination phone number {msg['dest']}")

        for dev in devs:
            log.debug(f"processing device={dev!r} message={msg!r}")
            clist = contacts.store.lookup(msg['sender'], dev['telegram_id'])
            name = str(msg['sender'])
            if clist is not None and len(clist) > 0:
                try:
                    name = f"{clist[0]['name']} ({clist[0]['phonetype']}, {msg['sender']})"
                except Exception as e:
                    log.warning(f"receive_sms_message: error formatting contact {clist[0]!r}")

            msgtext = f"SMS from: {name}\n{msg['text']!s}"
            self.updater.bot.sendMessage(chat_id=dev['telegram_id'], text=msgtext)

        return True, "accepted"

    async def start_async(self):
        loop = asyncio.get_running_loop()
        http = http_server.create(self.cf, self)
        await loop.create_server(http, self.cf.WEB_LISTEN_IP, port=self.cf.WEB_LISTEN_PORT)
        log.info(f"listening for incoming HTTP connections at {self.cf.WEB_LISTEN_IP!s}:{self.cf.WEB_LISTEN_PORT!s}")

    def stop(self):
        log.debug('stopping Goeep bot...')
        if self.updater:
            log.debug('stopping updater...')
            self.updater.stop()
            log.debug('updater stopped')
        log.debug('bot stopped')


if __name__ == '__main__':
    bot = GoeepBot('goeepbot', config)
    bot.start()
