import sqlite3
import config
from contextlib import contextmanager

class UserStore(object):
    def __init__(self, cf):
        self.cf = cf


    @contextmanager
    def cursor(self):
        db = sqlite3.connect(self.cf.USER_DATABASE)
        cur = db.cursor()
        try:
            yield cur
        finally:
            db.commit()
            db.close()

    def init_db(self):
        with self.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (id varchar, country varchar, phone varchar, ip varchar, port integer, username varchar, password varchar, telegram_id varchar)
                """)

    def add_user(self, did, country, phone, ip, port, username, password, tgid):
        with self.cursor() as cur:
            cur.execute("""
               INSERT INTO users (id, country, phone, ip, port, username, password, telegram_id) values (?, ?, ?, ?, ?, ?, ?, ?)
                """, (did, country, phone, ip, port, username, password, tgid))

    def remove_user(self, did, tgid):
        with self.cursor() as cur:
            cur.execute("""
                DELETE FROM users WHERE id = ? and telegram_id = ?
                """, (did, tgid))

    def _map(self, records):
        res = []
        for x in records:
            res.append({
                "id": x[0],
                "country": x[1],
                "phone": x[2],
                "ip": x[3],
                "port": x[4],
                "username": x[5],
                "password": x[6],
                "telegram_id": x[7],
            })
        return res

    def get_by_id(self, tgid):
        with self.cursor() as cur:
            cur.execute("""
                SELECT * FROM users WHERE telegram_id= ?
                """, (tgid,))
            try:
                return self._map(cur.fetchall())
            except Exception as e:
                return None

    def get_by_phone(self, phone):
        with self.cursor() as cur:
            cur.execute("""
                SELECT * FROM users WHERE phone = ?
                """, (phone,))
            try:
                return self._map(cur.fetchall())
            except Exception as e:
                return None

store = UserStore(config)
