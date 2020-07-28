from __future__ import print_function
import googleapiclient
from googleapiclient.discovery import build
from httplib2 import Http
from oauth2client import file, client, tools
import oauth2client.client

import tempfile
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
DEFAULT_CREDENTIALS_FILE = 'gapi_credentials.%s.json'
DEFAULT_TOKEN_FILE = 'gapi_token.%s.json'

SYNC_OK = 0
SYNC_FAILED = 1
SYNC_REAUTH_NEEDED = 2
SYNC_TOKEN_ERROR = 3

class ContactStore(object):
    def __init__(self, cf):
        self.cf = cf
        self.dbname = self.cf.GOOGLE_CONTACTS.get('database', DEFAULT_DATABASE_FILE) if hasattr(self.cf, 'GOOGLE_CONTACTS') else DEFAULT_DATABASE_FILE
        self.dbfile = str(os.environ.get("GOEEPBOT_GCONTACTS_DATABASE", os.path.join(self.cf.PROJECT_ROOT, self.dbname)))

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
        log.info(f"Using file at {self.dbfile} as contacts database")
        with self.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS contacts (id varchar, name varchar, phone varchar, phonetype varchar, telegram_id varchar)")
            cur.execute("CREATE TABLE IF NOT EXISTS sync(creds varchar, code varchar, token varchar, telegram_id varchar)")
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

    def get_all_creds(self):
        with self.cursor() as cur:
            cur.execute("SELECT * FROM sync")
            res = []
            try:
                for x in cur.fetchall():
                    res.append({
                        "creds": x[0],
                        "code": x[1],
                        "token": x[2],
                        "telegram_id": x[3],
                    })
                return res
            except Exception as e:
                return []

    def delete_creds(self, tgid):
        with self.cursor() as cur:
            cur.execute("DELETE FROM sync WHERE telegram_id = ?", (tgid,))

    def save_creds(self, creds, tgid):
        with self.cursor() as cur:
            cur.execute("DELETE FROM sync WHERE telegram_id = ?", (tgid,))
            cur.execute("INSERT INTO sync (creds, code, token, telegram_id) VALUES (?, ?, ?, ?)", (creds.get('creds', None), creds.get('code', None), creds.get('token', None), tgid))

#     def update_creds_code(self, code, tgid):
#         with self.cursor() as cur:
# #            cur.execute("UPDATE sync SET code = '?' WHERE telegram_id = '?'", (code, tgid))
#            cur.execute("""
#                 update sync set code = ? where telegram_id = ?
#             """, (code, tgid))

#     def update_sync_token(self, token, tgid):
#         with self.cursor() as cur:
#             cur.execute("UPDATE sync SET token = ? WHERE telegram_id = ?", (token, tgid))

    def get_creds(self, tgid):
        with self.cursor() as cur:
            cur.execute("""
                SELECT * FROM sync WHERE telegram_id = ?
                """, (tgid,))
            try:
                x = cur.fetchone()
                return {
                    "creds": x[0],
                    "code": x[1],
                    "token": x[2],
                    "telegram_id": x[3],
                }
            except Exception as e:
                return None

    def setup_sync_step1(self, creds, tgid):
        self.save_creds({"creds": creds}, tgid)

        tmpf = tempfile.NamedTemporaryFile(delete=False)
        tmpf.write(creds.encode())
        tmpf.close()

        flow = client.flow_from_clientsecrets(tmpf.name, SCOPES)
        flow.redirect_uri = client.OOB_CALLBACK_URN

        os.unlink(tmpf.name)

        return flow.step1_get_authorize_url()

    def setup_sync_step2(self, code, tgid):
        # self.update_creds_code(tgid, code)

        creds = self.get_creds(tgid)

        tmpf = tempfile.NamedTemporaryFile(delete=False)
        tmpf.write(creds['creds'].encode())
        tmpf.close()

        flow = client.flow_from_clientsecrets(tmpf.name, SCOPES)
        flow.redirect_uri = client.OOB_CALLBACK_URN

        new_creds = flow.step2_exchange(code)
        log.info(f"{tgid}: new creds: {new_creds.to_json()!s}")
        creds['code'] = new_creds.to_json()
        self.save_creds(creds, tgid)

        log.info(f"{tgid}: updated credentials code to {code}")
        creds = self.get_creds(tgid)
        log.info(f"{tgid}: credentials: {creds!r}")

        done, stat = self.sync_single_account(tgid, get_stats=True)
        if done == SYNC_OK:
            return f"OK, your contacts were synchronized. A few numbers: {stat['new']} new contacts, {stat['updated']} updated, {stat['removed']} removed, {stat['uptodate']} up-to-date"
        elif done == SYNC_FAILED:
            return f"Error synchronizing contacts: {stat!s}"
        elif done == SYNC_REAUTH_NEEDED:
            return f"Weird error: Google says that the token you provided is expired. Please, reauthenticate using {stat!s} and submit the new code using /reauth command."
        elif done == SYNC_TOKEN_ERROR:
            return f"Weird error: Google says returns the following error: {stat!s}. That's all I know. Try to initialize contacts sync from the beginning."

    def stop_sync(self, tgid):
        creds = self.get_creds(tgid)

        try:
            credsfh = tempfile.NamedTemporaryFile(delete=False)
            credsfh.write(creds['creds'].encode())
            credsfh.close()
            credsfile = credsfh.name

            log.info(f"{tgid}: wrote credentials ({len(creds['creds'])} bytes) to temporary file {credsfile}")

            tokenfh = tempfile.NamedTemporaryFile(delete=False)
            tokenfile = tokenfh.name
            if creds['code']:
                tokenfh.write(creds['code'].encode())
                tokenfh.close()
                log.info(f"{tgid}: wrote code ({len(creds['code'])} bytes) to temporary file {tokenfile}")
            else:
                log.info(f"{tgid}: sync code is None")

            store = file.Storage(tokenfile)
            screds = store.get()
            if screds and not screds.invalid:
                try:
                    screds.revoke(http=Http())
                except Exception as e:
                    log.warning(f"{tgid}: got error while revoking access token - no problem, we still delete it from the database: {e!s}")

                self.delete_creds(tgid)
                log.info(f"{tgid}: sync credentials were deleted from the database")
                return True

        finally:
            os.unlink(credsfile)
            os.unlink(tokenfile)

    def sync(self):
        accounts = self.get_all_creds()
        reauth_list = []
        for creds in accounts:
            done, msg = self.sync_single_account(creds['telegram_id'], creds=creds)
            if done == SYNC_REAUTH_NEEDED:
                reauth_list.append({
                    "telegram_id": creds['telegram_id'],
                    "authurl": msg
                })
        return reauth_list

    def sync_single_account(self, telegram_id, get_stats=False, creds=None):
        if creds is None:
            creds = self.get_creds(telegram_id)
        if creds is None or creds['creds'] is None or not len(creds['creds']):
            return (SYNC_FAILED, "Couldn't find appropriate credentials for telegram ID %s, please, run /sync_contacts again" % str(telegram_id))

        synctoken = creds.get('token', None)
        log.debug(f"{telegram_id}: got initial sync token {synctoken}")

        try:
            credsfh = tempfile.NamedTemporaryFile(delete=False)
            credsfh.write(creds['creds'].encode())
            credsfh.close()
            credsfile = credsfh.name

            log.info(f"{telegram_id}: wrote credentials ({len(creds['creds'])} bytes) to temporary file {credsfile}")

            tokenfh = tempfile.NamedTemporaryFile(delete=False)
            tokenfile = tokenfh.name
            if creds['code']:
                tokenfh.write(creds['code'].encode())
                tokenfh.close()
                log.info(f"{telegram_id}: wrote code ({len(creds['code'])} bytes) to temporary file {tokenfile}")
            else:
                log.info(f"{telegram_id}: sync code is None")


            # build People API service obejct
            store = file.Storage(tokenfile)
            screds = store.get()
            if not screds or screds.invalid:
                authurl = self.setup_sync_step1(creds['creds'], telegram_id)
                log.warning(f"{telegram_id}: token is expired, reauthenticate using {authurl}")
                return (SYNC_REAUTH_NEEDED, authurl)

            service = build('people', 'v1', http=screds.authorize(Http()))

            log.info(f"{telegram_id}: Google API service ready, starting sync")

            # fetch contacts (all if synctoken is None, updates otherwise)
            try:
                results = service.people().connections().list(
                    resourceName='people/me',
                    pageSize=2000,
                    requestSyncToken=True,
                    syncToken=synctoken,
                    personFields='names,phoneNumbers').execute()

                next_synctoken = results.get('nextSyncToken', None)
                log.debug(f"{telegram_id}: got next sync token {next_synctoken}")

                creds['token'] = next_synctoken
                self.save_creds(creds, telegram_id)

                # self.update_sync_token(next_synctoken, telegram_id)
                # self.set_current_sync_token(next_synctoken, telegram_id)

                next_pagetoken = results.get('nextPageToken', None)
                connections = results.get('connections', [])
                totalItems = results.get('totalItems', 0)
                log.debug(f"{telegram_id}: got next page token {next_pagetoken}")
                while next_pagetoken:
                    results = service.people().connections().list(
                        resourceName='people/me',
                        pageSize=2000,
                        pageToken=next_pagetoken,
                        syncToken=next_synctoken,
                        personFields='names,phoneNumbers').execute()
                    connections += results.get('connections', [])
                    next_pagetoken = results.get('nextPageToken', None)
                    log.debug(f"{telegram_id}: got next page token {next_pagetoken}")

                if synctoken:
                    log.debug(f'{telegram_id}: fetched {len(connections)} updates for contacts from Google, totalItems={totalItems}')
                else:
                    log.debug(f'{telegram_id}: fetched {len(connections)} contacts from Google, totalItems={totalItems}')
            except googleapiclient.errors.Error as e:
                log.error(f"{telegram_id}: got exception from googleapiclient: {e!s}")
                log.error(f"{telegram_id}: no contacts sync today")
                return (SYNC_FAILED, "Exception from googleapiclient: %s" % str(e))
            except oauth2client.client.HttpAccessTokenRefreshError as e:
                log.error(f"{telegram_id}: got exception from googleapiclient: {e!s}")
                log.error(f"{telegram_id}: no contacts sync today")
                return (SYNC_TOKEN_ERROR, "Exception from googleapiclient: %s" % str(e))


            # fetch existing contacts
            existing = self.get_by_telegram_id(telegram_id)
            log.debug(f"{telegram_id}: got {len(existing)} contacts in the local database")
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
                    log.debug(f"{telegram_id}: deleting all contact records for {names[0].get('displayName')} ({person.get('resourceName', None)})")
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
                                log.debug(f"{telegram_id}: updated contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                            else:
                                stat['uptodate'] += 1
                                pass # nothing to do, we do already have this information
                        else:
                            self.add_contact_record(new_contact)
                            stat['new'] += 1
                            log.debug(f"{telegram_id}: added new contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                            existmap[new_contact['id']][new_contact['phonetype']] = new_contact
                            # existmap[new_contact['id']][new_contact['phonetype']]['_synced'] = True
                    else:
                        self.add_contact_record(new_contact)
                        stat['new'] += 1
                        log.debug(f"{telegram_id}: added first new contact record of type {new_contact['phonetype']} for {new_contact['name']}")
                        existmap[new_contact['id']] = {}
                        existmap[new_contact['id']][new_contact['phonetype']] = new_contact
                        # existmap[new_contact['id']][new_contact['phonetype']]['_synced'] = True

            # for cid in existmap:
            #     for ctype in existmap[cid]:
            #         if '_synced' not in existmap[cid][ctype]:
            #             log.debug(f"removing stale contact record of type {ctype} for {existmap[cid][ctype]['name']}")
            #             self.remove_contact_record(existmap[cid][ctype])
            #             stat['removed'] += 1

            log.info(f"{telegram_id}: sync stats: {stat['new']} new, {stat['updated']} updated, {stat['removed']} removed, {stat['uptodate']} up-to-date ")

            return (SYNC_OK, stat if get_stats else None)

        finally:
            os.unlink(credsfile)
            os.unlink(tokenfile)






store = ContactStore(config)
