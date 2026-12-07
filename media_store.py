"""Private image assets: chat ownership, expiry and a per-account storage cap."""
import base64
import secrets
import time
from storage import StoreError

class MediaAssets:
    def __init__(self, store):
        self.store = store
        with store.db(True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS media_assets (
                id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                mime_type TEXT NOT NULL, content BLOB NOT NULL, created REAL NOT NULL, expires REAL NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS media_chat ON media_assets(chat_id)')

    def ensure_capacity(self, user_id):
        # Reserve room for the maximum result before a potentially charged call.
        from media_engine import MAX_IMAGE_BYTES
        with self.store.db() as db:
            used = db.execute('''SELECT COALESCE(SUM(length(a.content)),0) FROM media_assets a
                JOIN chats c ON c.id=a.chat_id WHERE c.user_id=? AND a.expires>?''',
                (user_id,time.time())).fetchone()[0]
        if used + MAX_IMAGE_BYTES > 25*1024*1024:
            raise StoreError('Image storage needs 4 MB free before generation. Download images and delete old image chats first.')

    def save(self, user_id, chat_id, image):
        from media_engine import validate_image
        image = validate_image(image)  # Validate generated output again at the storage boundary.
        content = base64.b64decode(image['data'], validate=True)
        asset_id, now = secrets.token_urlsafe(24), time.time()
        with self.store.db(True) as db:
            db.execute('DELETE FROM media_assets WHERE expires<?', (now,))
            if not db.execute('SELECT 1 FROM chats WHERE id=? AND user_id=?', (chat_id,user_id)).fetchone():
                raise StoreError('Chat not found.')
            used = db.execute('''SELECT COALESCE(SUM(length(a.content)),0) FROM media_assets a
                JOIN chats c ON c.id=a.chat_id WHERE c.user_id=?''',(user_id,)).fetchone()[0]
            if used + len(content) > 25*1024*1024:
                raise StoreError('Image storage is full (25 MB). Download images and delete old image chats first.')
            db.execute('INSERT INTO media_assets VALUES(?,?,?,?,?,?)',
                       (asset_id,chat_id,image['mime_type'],content,now,now+30*86400))
        return {'url':'/api/v1/media/assets/'+asset_id, 'mime_type':image['mime_type'],
                'expires_at':now+30*86400, 'width':image.get('width'), 'height':image.get('height')}

    def get(self, user_id, asset_id):
        with self.store.db() as db:
            return db.execute('''SELECT a.mime_type,a.content FROM media_assets a JOIN chats c ON c.id=a.chat_id
                WHERE a.id=? AND c.user_id=? AND a.expires>?''',(asset_id,user_id,time.time())).fetchone()
