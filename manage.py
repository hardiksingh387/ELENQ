"""Local administrator tools. No network calls and no secret values in output."""
import argparse
import getpass
import os
import sqlite3
import time
from pathlib import Path
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash
from storage import Store


def main():
    load_dotenv()
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('integrity')
    backup=sub.add_parser('backup'); backup.add_argument('destination')
    plan=sub.add_parser('set-plan'); plan.add_argument('email'); plan.add_argument('plan',choices=['free','pro','team'])
    reset=sub.add_parser('reset-password'); reset.add_argument('email')
    sub.add_parser('prune-expired')
    args=parser.parse_args()
    path=os.getenv('ELENQ_DATABASE_PATH',str(Path(__file__).resolve().parent/'instance'/'elenq.sqlite3'))
    store=Store(path)
    if args.command=='integrity':
        with store.db() as db: print(db.execute('PRAGMA integrity_check').fetchone()[0])
    elif args.command=='backup':
        target=Path(args.destination).resolve()
        if target.exists(): parser.error('Backup destination already exists; choose a new filename.')
        target.parent.mkdir(parents=True,exist_ok=True)
        with store.db() as source, sqlite3.connect(target) as destination: source.backup(destination)
        print('Database backup completed. Back up the encryption key separately.')
    elif args.command=='prune-expired':
        with store.db(True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='media_assets'").fetchone():
                db.execute('DELETE FROM media_assets WHERE expires<?',(time.time(),))
            db.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
            db.execute('DELETE FROM api_tokens WHERE expires<?',(time.time(),))
            db.execute('DELETE FROM rate_events WHERE occurred<?',(time.time()-3600,))
            db.execute("UPDATE requests SET state=NULL,token_hash=NULL,status='expired' WHERE status IN ('running','pending') AND deadline<?",(time.time()-60,))
        print('Expired sessions, tokens, generated images and unfinished request state pruned; chats retained.')
    else:
        user=store.find_user(args.email.strip().lower())
        if not user: parser.error('Account not found.')
        if args.command=='set-plan':
            with store.db(True) as db: db.execute('UPDATE users SET plan=? WHERE id=?',(args.plan,user['id']))
            print('Server-side plan updated. This command does not charge or subscribe the user.')
        else:
            password=getpass.getpass('New password (12-128 characters): ')
            if not 12<=len(password)<=128 or password!=getpass.getpass('Repeat password: '): parser.error('Passwords do not match or length is invalid.')
            with store.db(True) as db:
                db.execute('UPDATE users SET password_hash=? WHERE id=?',(generate_password_hash(password),user['id']))
                db.execute('DELETE FROM sessions WHERE user_id=?',(user['id'],))
                db.execute('DELETE FROM api_tokens WHERE user_id=?',(user['id'],))
            print('Password changed. Sessions and client tokens revoked.')

if __name__=='__main__': main()
