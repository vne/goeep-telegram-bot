from __future__ import print_function
import googleapiclient
from googleapiclient.discovery import build
from httplib2 import Http
from oauth2client import file, client, tools

import logging
import sqlite3
import config
import os
from contextlib import contextmanager

import pprint
pp = pprint.PrettyPrinter(indent=4)

log = logging.getLogger('goeep.bot.contacts')

# If modifying these scopes, delete the file token.json.
SCOPES = 'https://www.googleapis.com/auth/contacts.readonly'

DEFAULT_DATABASE_FILE = 'contacts.sqlite3'
DEFAULT_CREDENTIALS_FILE = 'gapi_credentials.json'
DEFAULT_TOKEN_FILE = 'gapi_token.json'

class ContactStore(object):
    def __init__(self, cf):
        self.cf = cf
        self.dbname = self.cf.GOOGLE_CONTACTS.get('database', DEFAULT_DATABASE_FILE) if hasattr(self.cf, 'GOOGLE_CONTACTS') else DEFAULT_DATABASE_FILE
        self.dbfile = str(os.environ.get("GOEEPBOT_GCONTACTS_DATABASE", os.path.join(self.cf.PROJECT_ROOT, self.dbname)))
        log.info(f"Using file at {self.dbfile} as contacts database")

    @contextmanager
    def cursor(self):
        db = sqlite3.connect(self.dbfile)
        cur = db.cursor()
        try:
            yield cur
        finally:
            db.commit()
            db.close()

    def init_db(self):
        with self.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS contacts (id varchar, name varchar, phone varchar, phonetype varchar, telegram_id varchar)")
            cur.execute("CREATE TABLE IF NOT EXISTS sync(token varchar, telegram_id varchar)")
        self._initialized = True

    # def add_contact(self, uid, name, phones, tgid):
    #     with self.cursor() as cur:
    #         for phone in phones:
    #             cur.execute("""
    #                 INSERT INTO contacts (id, name, phone, phonetype, telegram_id) values (?, ?, ?, ?, ?)
    #                 """, (uid, name, phone[0], phone[1], tgid))

    # def remove_contact(self, uid, tgid):
    #     with self.cursor() as cur:
    #         cur.execute("""
    #             DELETE FROM contacts WHERE id = ? and telegram_id = ?
    #             """, (uid, tgid))

    def get_current_sync_token(self, tgid):
        with self.cursor() as cur:
            cur.execute("SELECT * FROM sync WHERE telegram_id = ?", (tgid,))
            tokens = cur.fetchall()
            if len(tokens) == 0:
                log.debug(f"no sync token was found for telegram ID {tgid}")
                return None
            elif len(tokens) > 1:
                log.warning(f"removing all existing sync tokens for telegram ID {tgid} since there are more than 1 in the database")
                cur.execute("DELETE FROM sync WHERE telegram_id = ?", (tgid,))
                return None
            return tokens[0][0]

    def set_current_sync_token(self, token, tgid):
        with self.cursor() as cur:
            curtoken = self.get_current_sync_token(tgid)
            if curtoken:
                cur.execute("UPDATE sync SET token = ? WHERE telegram_id = ?", (token, tgid))
            else:
                cur.execute("INSERT INTO sync (token, telegram_id) VALUES (?, ?)", (token, tgid))


    def _map(self, records):
        res = []
        for x in records:
            res.append({
                "id": x[0],
                "name": x[1],
                "phone": x[2],
                "phonetype": x[3],
                "telegram_id": x[4],
            })
        return res

    def get_by_telegram_id(self, tgid):
        with self.cursor() as cur:
            cur.execute("""
                SELECT * FROM contacts WHERE telegram_id = ?
                """, (tgid,))
            try:
                return self._map(cur.fetchall())
            except Exception as e:
                return None

    def lookup(self, phone, tgid):
        try:
            with self.cursor() as cur:
                cur.execute("""
                    SELECT * FROM contacts WHERE phone = ? and telegram_id = ?
                    """, (phone, tgid))
                try:
                    return self._map(cur.fetchall())
                except Exception as e:
                    return None
        except sqlite3.OperationalError as e:
            log.error(f"Database lookup error: {e!s}")
            return None

    def add_contact_record(self, contact):
        with self.cursor() as cur:
            cur.execute(
                """
                    INSERT INTO contacts (id, name, phone, phonetype, telegram_id) values (?, ?, ?, ?, ?)
                """,
                (contact['id'], contact['name'], contact['phone'], contact['phonetype'], contact['telegram_id'])
            )

    def update_contact_record(self, contact):
        with self.cursor() as cur:
            cur.execute(
                """
                    UPDATE contacts SET name = ?, phone = ? WHERE id = ? AND phonetype = ? and telegram_id = ?
                """,
                (contact['name'], contact['phone'], contact['id'], contact['phonetype'], contact['telegram_id'])
            )

    # def remove_contact_record(self, contact):
    #     with self.cursor() as cur:
    #         cur.execute(
    #             """
    #                 DELETE FROM contacts WHERE phonetype = ? AND telegram_id = ? AND id = ?
    #             """,
    #             (contact['phonetype'], contact['telegram_id'], contact['id'])
    #         )

    def remove_all_contact_records(self, pid, tgid):
        with self.cursor() as cur:
            cur.execute(
                """
                    DELETE FROM contacts WHERE id = ? AND telegram_id = ?
                """,
                (contact['id'], contact['telegram_id'])
            )



    def sync(self):
        telegram_id = self.cf.GOOGLE_CONTACTS.get('telegram_id', None)
        if telegram_id is None:
            log.error(f"GOOGLE_CONTACTS.telegram_id is not set, can't synchronize contacts")
            return
        credsfile = self.cf.GOOGLE_CONTACTS.get('credentials', os.path.join(self.cf.PROJECT_ROOT, DEFAULT_CREDENTIALS_FILE))
        if credsfile is None or not os.path.exists(credsfile):
            log.error(f"GOOGLE_CONTACTS.credentaials file couldn't be read from {credsfile}, can't synchronize contacts")
            return
        log.debug(f"using credentials from file {credsfile}")
        tokenfile = str(os.environ.get("GOEEPBOT_GCONTACTS_TOKEN", os.path.join(self.cf.PROJECT_ROOT, DEFAULT_TOKEN_FILE)))
        log.debug(f"using token from file {tokenfile}")

        synctoken = self.get_current_sync_token(telegram_id)
        log.debug(f"got initial sync token {synctoken}")

        # build People API service obejct
        store = file.Storage(tokenfile)
        creds = store.get()
        if not creds or creds.invalid:
            flow = client.flow_from_clientsecrets(credsfile, SCOPES)
            creds = tools.run_flow(flow, store)
        service = build('people', 'v1', http=creds.authorize(Http()))

        # fetch contacts (all if synctoken is None, updates otherwise)
        try:
            results = service.people().connections().list(
                resourceName='people/me',
                pageSize=2000,
                requestSyncToken=True,
                syncToken=synctoken,
                personFields='names,phoneNumbers').execute()

            next_synctoken = results.get('nextSyncToken', None)
            log.debug(f"got next sync token {next_synctoken}")
            self.set_current_sync_token(next_synctoken, telegram_id)

            next_pagetoken = results.get('nextPageToken', None)
            connections = results.get('connections', [])
            totalItems = results.get('totalItems', 0)
            log.debug(f"got next page token {next_pagetoken}")
            while next_pagetoken:
                results = service.people().connections().list(
                    resourceName='people/me',
                    pageSize=2000,
                    pageToken=next_pagetoken,
                    syncToken=next_synctoken,
                    personFields='names,phoneNumbers').execute()
                connections += results.get('connections', [])
                next_pagetoken = results.get('nextPageToken', None)
                log.debug(f"got next page token {next_pagetoken}")

            if synctoken:
                log.debug(f'fetched {len(connections)} updates for contacts from Google, totalItems={totalItems}')
            else:
                log.debug(f'fetched {len(connections)} contacts from Google, totalItems={totalItems}')
        except googleapiclient.errors.Error as e:
            log.error(f"got exception from googleapiclient: {e!s}")
            log.error(f"no contacts sync today")
            return

        # fetch existing contacts
        existing = self.get_by_telegram_id(telegram_id)
        log.debug(f"got {len(existing)} contacts in the local database")
        existmap = {}
        for e in existing:
            if e['id'] not in existmap:
                existmap[e['id']] = { e['phonetype']: e }

        stat = { "new": 0, "updated": 0, "removed": 0, "uptodate": 0 }
        # update database with the new information if necessary
        for person in connections:
            names = person.get('names', [])
            phones = [ (x.get('value'), x.get('type')) for x in person.get('phoneNumbers', []) ]
            if not len(phones) or not len(names):
                continue
            if 'metadata' in person and 'deleted' in person['metadata'] and person['metadata']['deleted']:
                log.debug(f"deleting all contact records for {names[0].get('displayName')} ({person.get('resourceName', None)})")
                self.remove_all_contact_records(person.get('resourceName', None), telegram_id)
                stat['removed'] += 1
                continue
            for phone in phones:
                new_contact = {
                    "id": person.get('resourceName', None),
                    "name": names[0].get('displayName'),
                    "telegram_id": telegram_id,
                    "phone": phone[0],
                    "phonetype": phone[1],
                }
                if new_contact['id'] in existmap:
                    if new_contact['phonetype'] in existmap[new_contact['id']]:
                        # existmap[new_contact['id']][new_contact['phonetype']]['_synced'] = True
                        db_contact = existmap[new_contact['id']][new_contact['phonetype']]
                        if db_contact['phone'] != new_contact['phone']:
                            self.update_contact_record(new_contact)
                            stat['updated'] += 1
                            log.debug(f"updated contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                        else:
                            stat['uptodate'] += 1
                            pass # nothing to do, we do already have this information
                    else:
                        self.add_contact_record(new_contact)
                        stat['new'] += 1
                        log.debug(f"added new contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                        existmap[new_contact['id']][new_contact['phonetype']] = new_contact
                        # existmap[new_contact['id']][new_contact['phonetype']]['_synced'] = True
                else:
                    self.add_contact_record(new_contact)
                    stat['new'] += 1
                    log.debug(f"added first new contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                    existmap[new_contact['id']] = {}
                    existmap[new_contact['id']][new_contact['phonetype']] = new_contact
                    # existmap[new_contact['id']][new_contact['phonetype']]['_synced'] = True

        # for cid in existmap:
        #     for ctype in existmap[cid]:
        #         if '_synced' not in existmap[cid][ctype]:
        #             log.debug(f"removing stale contact record of type {ctype} for {existmap[cid][ctype]['name']}")
        #             self.remove_contact_record(existmap[cid][ctype])
        #             stat['removed'] += 1

        log.info(f"sync stats: {stat['new']} new, {stat['updated']} updated, {stat['removed']} removed, {stat['uptodate']} up-to-date ")







store = ContactStore(config)
