import sqlite3
import datetime
from flask import Flask, request, jsonify, render_template, g, abort

app = Flask(__name__)
DATABASE = 'kudos.db'

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                role TEXT DEFAULT 'user'
            );
            CREATE TABLE IF NOT EXISTS kudos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_visible INTEGER DEFAULT 1,
                moderated_by INTEGER,
                moderated_at TIMESTAMP,
                reason TEXT,
                FOREIGN KEY (sender_id) REFERENCES users(id),
                FOREIGN KEY (receiver_id) REFERENCES users(id),
                FOREIGN KEY (moderated_by) REFERENCES users(id)
            );
            INSERT OR IGNORE INTO users (id, username, role) VALUES (1, 'alice', 'user');
            INSERT OR IGNORE INTO users (id, username, role) VALUES (2, 'bob', 'user');
            INSERT OR IGNORE INTO users (id, username, role) VALUES (3, 'carol', 'user');
            INSERT OR IGNORE INTO users (id, username, role) VALUES (4, 'admin', 'admin');
        ''')
        db.commit()

@app.route('/')
def index():
    # In production, real auth would be used; for demo we accept ?role=admin
    role = request.args.get('role', 'user')
    return render_template('index.html', role=role)

@app.route('/api/users')
def api_users():
    db = get_db()
    users = db.execute('SELECT id, username FROM users').fetchall()
    return jsonify([{'id': u['id'], 'username': u['username']} for u in users])

@app.route('/api/kudos/feed')
def api_kudos_feed():
    db = get_db()
    kudos = db.execute('''
        SELECT k.id, s.username AS sender, r.username AS receiver,
               k.message, k.created_at
        FROM kudos k
        JOIN users s ON k.sender_id = s.id
        JOIN users r ON k.receiver_id = r.id
        WHERE k.is_visible = 1
        ORDER BY k.created_at DESC
        LIMIT 20
    ''').fetchall()
    return jsonify([{
        'id': k['id'],
        'sender': k['sender'],
        'receiver': k['receiver'],
        'message': k['message'],
        'created_at': k['created_at']
    } for k in kudos])

@app.route('/api/kudos', methods=['POST'])
def api_create_kudos():
    data = request.get_json()
    sender_id = data.get('sender_id')
    receiver_id = data.get('receiver_id')
    message = data.get('message', '').strip()

    if not sender_id or not receiver_id or not message:
        return jsonify({'error': 'Missing fields'}), 400
    if len(message) > 500:
        return jsonify({'error': 'Message too long'}), 400
    if sender_id == receiver_id:
        return jsonify({'error': 'Cannot send kudos to yourself'}), 400

    db = get_db()
    # Simple duplicate prevention (within 10 sec)
    recent = db.execute('''
        SELECT id FROM kudos
        WHERE sender_id = ? AND receiver_id = ?
        AND created_at > datetime('now', '-10 seconds')
    ''', (sender_id, receiver_id)).fetchone()
    if recent:
        return jsonify({'error': 'Please wait before sending another kudos to the same person'}), 429

    db.execute('INSERT INTO kudos (sender_id, receiver_id, message) VALUES (?, ?, ?)',
               (sender_id, receiver_id, message))
    db.commit()
    return jsonify({'success': True}), 201

@app.route('/api/kudos/all')
def api_kudos_all():
    role = request.args.get('role', 'user')
    if role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403

    db = get_db()
    kudos = db.execute('''
        SELECT k.*, s.username AS sender, r.username AS receiver
        FROM kudos k
        JOIN users s ON k.sender_id = s.id
        JOIN users r ON k.receiver_id = r.id
        ORDER BY k.created_at DESC
    ''').fetchall()
    return jsonify([dict(k) for k in kudos])

@app.route('/api/kudos/<int:kudos_id>', methods=['PATCH'])
def api_moderate_kudos(kudos_id):
    role = request.args.get('role', 'user')
    if role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403

    data = request.get_json()
    db = get_db()
    if 'is_visible' in data:
        db.execute('UPDATE kudos SET is_visible = ?, moderated_by = 4, moderated_at = CURRENT_TIMESTAMP, reason = ? WHERE id = ?',
                   (data['is_visible'], data.get('reason', ''), kudos_id))
    elif data.get('delete'):
        db.execute('DELETE FROM kudos WHERE id = ?', (kudos_id,))
    db.commit()
    return jsonify({'success': True})

if __name__ == '__main__':
    init_db()
    app.run(debug=True)