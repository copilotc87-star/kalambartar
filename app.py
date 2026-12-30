import os
import sqlite3
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, session, g, send_from_directory, jsonify
from werkzeug.utils import secure_filename
import cloudinary
import cloudinary.uploader
import requests

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'super-secret-lms-key-0147')

# --- Database configuration ---
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    if DATABASE_URL.startswith('postgres://'):
        DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
else:
    DATABASE = os.path.join(app.root_path, 'lms.db')

UPLOAD_FOLDER = os.path.join(app.root_path, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

CLOUDINARY_URL = os.environ.get('CLOUDINARY_URL')
if CLOUDINARY_URL:
    cloudinary.config(cloudinary_url=CLOUDINARY_URL)

def save_upload(file, folder='lms'):
    filename = secure_filename(file.filename)
    if CLOUDINARY_URL:
        res = cloudinary.uploader.upload(file, folder=folder, resource_type='auto')
        return res.get('secure_url')
    else:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        return filename

# -----------------------------------------------------------------------------
# Database Helpers (psycopg3 + sqlite3)
# -----------------------------------------------------------------------------
try:
    import psycopg
    from psycopg.rows import dict_row
    USE_PG = bool(DATABASE_URL)
except Exception:
    USE_PG = False

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        if USE_PG:
            db = g._database = psycopg.connect(DATABASE_URL)
            db.autocommit = True
        else:
            db = g._database = sqlite3.connect(DATABASE)
            db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def _adapt_query(query):
    if USE_PG:
        return query.replace('?', '%s')
    return query

def query_db(query, args=(), one=False):
    db = get_db()
    q = _adapt_query(query)
    if USE_PG:
        cur = db.cursor(row_factory=dict_row)
    else:
        cur = db.cursor()
    cur.execute(q, args)
    rv = cur.fetchall()
    cur.close()
    if rv:
        return rv[0] if one else rv
    return None if one else []

def execute_db(query, args=()):
    db = get_db()
    q = _adapt_query(query)
    cur = db.cursor()
    cur.execute(q, args)
    if not USE_PG:
        db.commit()
    last_id = None
    try:
        if USE_PG:
            cur.execute('SELECT LASTVAL()')
            last_id = cur.fetchone()[0]
        else:
            last_id = cur.lastrowid
    except Exception:
        last_id = None
    cur.close()
    return last_id

def log_activity(user_id, action, details=''):
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    try:
        execute_db('INSERT INTO activity_logs (user_id, action, details, created_at) VALUES (?, ?, ?, ?)',
                   [user_id, action, details, now_str])
    except Exception:
        pass

# -----------------------------------------------------------------------------
# Initial DB Schema Setup
# -----------------------------------------------------------------------------
def init_db():
    with app.app_context():
        db = get_db()
        cur = db.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                full_name TEXT NOT NULL,
                subject TEXT DEFAULT '',
                avatar_url TEXT
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                full_name TEXT NOT NULL,
                subject TEXT DEFAULT '',
                avatar_url TEXT
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS groups (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                created_by_id INTEGER NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_by_id INTEGER NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS group_members (
                id SERIAL PRIMARY KEY,
                group_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS group_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id SERIAL PRIMARY KEY,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER,
                group_id INTEGER,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                is_group INTEGER DEFAULT 0,
                reply_to_id INTEGER
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER,
                group_id INTEGER,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                is_group INTEGER DEFAULT 0,
                reply_to_id INTEGER
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS assignments (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                teacher_id INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                teacher_id INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS submissions (
                id SERIAL PRIMARY KEY,
                assignment_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                content TEXT,
                file_path TEXT,
                grade REAL,
                feedback TEXT,
                submitted_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                content TEXT,
                file_path TEXT,
                grade REAL,
                feedback TEXT,
                submitted_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS handouts (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                file_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                uploaded_by_id INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS handouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                file_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                uploaded_by_id INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS virtual_classes (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                platform TEXT NOT NULL,
                link TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS virtual_classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                platform TEXT NOT NULL,
                link TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS exams (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                duration_minutes INTEGER DEFAULT 0,
                record_grade INTEGER DEFAULT 1,
                negative_marking REAL DEFAULT 0
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                duration_minutes INTEGER DEFAULT 0,
                record_grade INTEGER DEFAULT 1,
                negative_marking REAL DEFAULT 0
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS questions (
                id SERIAL PRIMARY KEY,
                exam_id INTEGER NOT NULL,
                qtype TEXT DEFAULT 'mcq',
                text TEXT NOT NULL,
                option_a TEXT,
                option_b TEXT,
                option_c TEXT,
                option_d TEXT,
                correct_option TEXT NOT NULL,
                image_url TEXT
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                qtype TEXT DEFAULT 'mcq',
                text TEXT NOT NULL,
                option_a TEXT,
                option_b TEXT,
                option_c TEXT,
                option_d TEXT,
                correct_option TEXT NOT NULL,
                image_url TEXT
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS exam_results (
                id SERIAL PRIMARY KEY,
                exam_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                score REAL NOT NULL,
                total_questions INTEGER NOT NULL,
                submitted_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS exam_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                score REAL NOT NULL,
                total_questions INTEGER NOT NULL,
                submitted_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS grades (
                id SERIAL PRIMARY KEY,
                student_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                score REAL NOT NULL,
                max_score REAL DEFAULT 20.0,
                teacher_id INTEGER NOT NULL,
                date_recorded TEXT NOT NULL,
                notes TEXT
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS grades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                score REAL NOT NULL,
                max_score REAL DEFAULT 20.0,
                teacher_id INTEGER NOT NULL,
                date_recorded TEXT NOT NULL,
                notes TEXT
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS attendance (
                id SERIAL PRIMARY KEY,
                student_id INTEGER NOT NULL,
                course_name TEXT NOT NULL,
                status TEXT NOT NULL,
                date TEXT NOT NULL,
                recorded_by_id INTEGER NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_name TEXT NOT NULL,
                status TEXT NOT NULL,
                date TEXT NOT NULL,
                recorded_by_id INTEGER NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS advertisements (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                image_url TEXT,
                target_url TEXT,
                html_content TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS advertisements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                image_url TEXT,
                target_url TEXT,
                html_content TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS support_tickets (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                reply TEXT
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                reply TEXT
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS ai_chats (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS ai_chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS activity_logs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL
            )
        ''' if USE_PG else '''
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL
            )
        ''')
        if not USE_PG:
            db.commit()
        cur.close()

        if not USE_PG:
            for alter in [
                "ALTER TABLE users ADD COLUMN subject TEXT DEFAULT ''",
                "ALTER TABLE users ADD COLUMN avatar_url TEXT",
                "ALTER TABLE exams ADD COLUMN duration_minutes INTEGER DEFAULT 0",
                "ALTER TABLE exams ADD COLUMN record_grade INTEGER DEFAULT 1",
                "ALTER TABLE exams ADD COLUMN negative_marking REAL DEFAULT 0",
                "ALTER TABLE questions ADD COLUMN qtype TEXT DEFAULT 'mcq'",
                "ALTER TABLE questions ADD COLUMN image_url TEXT",
                "ALTER TABLE messages ADD COLUMN reply_to_id INTEGER"
            ]:
                try:
                    db.execute(alter)
                except Exception:
                    pass
            db.commit()

        admin = query_db('SELECT * FROM users WHERE username = ?', ['admin'], one=True)
        if not admin:
            execute_db('INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)',
                       ['admin', '0147', 'admin', 'مدیر ارشد سامانه'])

        seed_users = [
            ("ali91", "9135", "student", "علی پورمهدی سنگستانی", ""),
            ("sadra90", "6589", "student", "محمد صدرا پاکدامن سردرودی", ""),
            ("mohammadali65", "2856", "student", "محمد علی بابائی سردرود", ""),
            ("amir2052", "9871", "student", "امیر مهدی محمودی", ""),
            ("amin25", "3658", "student", "امین بهلولی", ""),
            ("amirhossein67", "6375", "student", "امیرحسین پورنصیر سردرود", ""),
            ("amirreza91", "5695", "student", "امیر رضا پورنصیر سردرود", ""),
            ("taham5", "2595", "student", "طاها محسنی", ""),
            ("mohammadtaha5", "9856", "student", "محمد طاها گواهی", ""),
            ("amirmahdi52", "5263", "student", "امیرمهدی محمودی", ""),
            ("mohroh25", "3696", "student", "محمد امین روح روان آذر", ""),
            ("tahae", "6582", "student", "طاها سلمانی فروغی", ""),
        ]
        for uname, pw, role, fname, subj in seed_users:
            existing = query_db('SELECT * FROM users WHERE username = ?', [uname], one=True)
            if not existing:
                execute_db('INSERT INTO users (username, password, role, full_name, subject) VALUES (?, ?, ?, ?, ?)',
                           [uname, pw, role, fname, subj])

init_db()

# -----------------------------------------------------------------------------
# Context Processor & Auth Helpers
# -----------------------------------------------------------------------------
def get_current_user():
    if 'user_id' in session:
        return query_db('SELECT * FROM users WHERE id = ?', [session['user_id']], one=True)
    return None

@app.context_processor
def inject_user_and_ads():
    current_user = get_current_user()
    try:
        ads = query_db('SELECT * FROM advertisements WHERE is_active = 1')
    except Exception:
        ads = []
    return dict(current_user=current_user, active_ads=ads)

def login_required(role=None):
    def decorator(f):
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                flash('لطفا ابتدا وارد حساب کاربری خود شوید.', 'danger')
                return redirect(url_for('login'))
            if role and user['role'] != role and user['role'] != 'admin':
                flash('شما دسترسی لازم برای این بخش را ندارید.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        wrapped.__name__ = f.__name__
        return wrapped
    return decorator

# -----------------------------------------------------------------------------
# Routes
# -----------------------------------------------------------------------------
@app.route('/')
def index():
    if get_current_user():
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = query_db('SELECT * FROM users WHERE username = ? AND password = ?', [username, password], one=True)
        if user:
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['full_name'] = user['full_name']
            flash(f'خوش آمدید {user["full_name"]}', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('نام کاربری یا رمز عبور اشتباه است.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('با موفقیت خارج شدید.', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    student_count = query_db('SELECT COUNT(*) as c FROM users WHERE role = \'student\'', one=True)['c']
    teacher_count = query_db('SELECT COUNT(*) as c FROM users WHERE role = \'teacher\'', one=True)['c']
    assignment_count = query_db('SELECT COUNT(*) as c FROM assignments', one=True)['c']
    handout_count = query_db('SELECT COUNT(*) as c FROM handouts', one=True)['c']
    virtual_class_count = query_db('SELECT COUNT(*) as c FROM virtual_classes', one=True)['c']
    exam_count = query_db('SELECT COUNT(*) as c FROM exams', one=True)['c']
    return render_template('dashboard.html',
                           student_count=student_count,
                           teacher_count=teacher_count,
                           assignment_count=assignment_count,
                           handout_count=handout_count,
                           virtual_class_count=virtual_class_count,
                           exam_count=exam_count)

# -----------------------------------------------------------------------------
# Admin User Management
# -----------------------------------------------------------------------------
@app.route('/admin/users', methods=['GET', 'POST'])
@login_required('admin')
def admin_users():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        full_name = request.form.get('full_name')
        role = request.form.get('role')
        subject = request.form.get('subject', '')
        existing = query_db('SELECT * FROM users WHERE username = ?', [username], one=True)
        if existing:
            flash('این نام کاربری قبلاً ثبت شده است.', 'warning')
        else:
            execute_db('INSERT INTO users (username, password, role, full_name, subject) VALUES (?, ?, ?, ?, ?)',
                       [username, password, role, full_name, subject])
            log_activity(session.get('user_id'), 'ایجاد کاربر جدید', f'{username} ({role}) - {full_name}')
            flash('کاربر جدید با موفقیت تعریف شد.', 'success')
        return redirect(url_for('admin_users'))
    users = query_db('SELECT * FROM users')
    return render_template('admin_users.html', users=users)

@app.route('/admin/users/delete/<int:user_id>')
@login_required('admin')
def admin_delete_user(user_id):
    if user_id == session.get('user_id'):
        flash('امکان حذف حساب کاربری جاری وجود ندارد.', 'danger')
        return redirect(url_for('admin_users'))
    execute_db('DELETE FROM users WHERE id = ?', [user_id])
    log_activity(session.get('user_id'), 'حذف کاربر', f'user_id={user_id}')
    flash('کاربر حذف شد.', 'info')
    return redirect(url_for('admin_users'))

@app.route('/admin/users/change_role/<int:user_id>', methods=['POST'])
@login_required('admin')
def admin_change_role(user_id):
    new_role = request.form.get('role')
    if new_role not in ['student', 'teacher', 'admin']:
        flash('نقش نامعتبر است.', 'danger')
        return redirect(url_for('admin_users'))
    user = query_db('SELECT * FROM users WHERE id = ?', [user_id], one=True)
    if not user:
        flash('کاربر یافت نشد.', 'danger')
        return redirect(url_for('admin_users'))
    if user_id == session.get('user_id'):
        flash('امکان تغییر نقش حساب کاربری جاری وجود ندارد.', 'warning')
        return redirect(url_for('admin_users'))
    execute_db('UPDATE users SET role = ? WHERE id = ?', [new_role, user_id])
    log_activity(session.get('user_id'), 'تغییر نقش کاربر', f'{user["username"]} → {new_role}')
    flash('نقش کاربر تغییر کرد.', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/users/change_password/<int:user_id>', methods=['POST'])
@login_required('admin')
def admin_change_password(user_id):
    new_password = request.form.get('new_password')
    if not new_password or len(new_password) < 4:
        flash('رمز جدید باید حداقل ۴ کاراکتر باشد.', 'warning')
        return redirect(url_for('admin_users'))
    user = query_db('SELECT * FROM users WHERE id = ?', [user_id], one=True)
    if not user:
        flash('کاربر یافت نشد.', 'danger')
        return redirect(url_for('admin_users'))
    execute_db('UPDATE users SET password = ? WHERE id = ?', [new_password, user_id])
    log_activity(session.get('user_id'), 'تغییر رمز کاربر توسط ادمین', f'{user["username"]}: {user["password"]} → {new_password}')
    flash('رمز عبور کاربر تغییر کرد.', 'success')
    return redirect(url_for('admin_users'))

# -----------------------------------------------------------------------------
# Admin Messages Monitor + delete
# -----------------------------------------------------------------------------
@app.route('/admin/messages')
@login_required('admin')
def admin_messages():
    all_msgs_raw = query_db('''
        SELECT m.*,
               u1.full_name as sender_name, u1.username as sender_username,
               u2.full_name as receiver_name, u2.username as receiver_username,
               g.name as group_name
        FROM messages m
        JOIN users u1 ON m.sender_id = u1.id
        LEFT JOIN users u2 ON m.receiver_id = u2.id
        LEFT JOIN groups g ON m.group_id = g.id
        ORDER BY m.id DESC
    ''')
    messages = []
    for r in all_msgs_raw:
        messages.append({
            'id': r['id'],
            'sender': {'full_name': r['sender_name'], 'username': r['sender_username']},
            'receiver': {'full_name': r['receiver_name'], 'username': r['receiver_username']} if r['receiver_id'] else None,
            'group': {'name': r['group_name']} if r['group_id'] else None,
            'is_group': bool(r['is_group']),
            'content': r['content'],
            'timestamp': datetime.strptime(r['timestamp'], '%Y-%m-%d %H:%M:%S') if ' ' in r['timestamp'] else datetime.utcnow()
        })
    return render_template('admin_messages.html', messages=messages)

@app.route('/admin/messages/delete/<int:msg_id>')
@login_required('admin')
def admin_delete_message(msg_id):
    execute_db('DELETE FROM messages WHERE id = ?', [msg_id])
    log_activity(session.get('user_id'), 'حذف پیام', f'msg_id={msg_id}')
    flash('پیام حذف شد.', 'info')
    return redirect(url_for('admin_messages'))

# -----------------------------------------------------------------------------
# Messaging
# -----------------------------------------------------------------------------
@app.route('/messaging', methods=['GET', 'POST'])
def messaging():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')

    if request.method == 'POST':
        msg_type = request.form.get('msg_type')
        content = request.form.get('content')
        reply_to_id = request.form.get('reply_to_id')
        if msg_type == 'dm':
            receiver_id = request.form.get('receiver_id')
            if receiver_id and content:
                execute_db('INSERT INTO messages (sender_id, receiver_id, content, timestamp, is_group, reply_to_id) VALUES (?, ?, ?, ?, 0, ?)',
                           [user['id'], int(receiver_id), content, now_str, int(reply_to_id) if reply_to_id else None])
                flash('پیام با موفقیت ارسال شد.', 'success')
        elif msg_type == 'group':
            group_id = request.form.get('group_id')
            if group_id and content:
                execute_db('INSERT INTO messages (sender_id, group_id, content, timestamp, is_group, reply_to_id) VALUES (?, ?, ?, ?, 1, ?)',
                           [user['id'], int(group_id), content, now_str, int(reply_to_id) if reply_to_id else None])
                flash('پیام گروهی ارسال شد.', 'success')
        return redirect(url_for('messaging'))

    dms_raw = query_db('''
        SELECT m.*, u1.full_name as sender_name, u1.username as sender_username,
               u2.full_name as receiver_name, u2.username as receiver_username
        FROM messages m
        JOIN users u1 ON m.sender_id = u1.id
        JOIN users u2 ON m.receiver_id = u2.id
        WHERE m.is_group = 0 AND (m.sender_id = ? OR m.receiver_id = ?)
        ORDER BY m.id ASC
    ''', [user['id'], user['id']])
    dms = []
    for d in dms_raw:
        dms.append({
            'id': d['id'],
            'sender_id': d['sender_id'],
            'sender': {'full_name': d['sender_name'], 'username': d['sender_username']},
            'receiver': {'full_name': d['receiver_name'], 'username': d['receiver_username']},
            'receiver_id': d['receiver_id'],
            'content': d['content'],
            'timestamp': datetime.strptime(d['timestamp'], '%Y-%m-%d %H:%M:%S') if ' ' in d['timestamp'] else datetime.utcnow(),
            'reply_to_id': d['reply_to_id']
        })

    group_msgs_raw = query_db('''
        SELECT m.*, u.full_name as sender_name, u.username as sender_username, g.name as group_name, g.id as group_id
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        JOIN groups g ON m.group_id = g.id
        JOIN group_members gm ON g.id = gm.group_id
        WHERE m.is_group = 1 AND gm.user_id = ?
        ORDER BY m.id ASC
    ''', [user['id']])
    group_msgs = []
    for gm in group_msgs_raw:
        group_msgs.append({
            'id': gm['id'],
            'sender_id': gm['sender_id'],
            'sender': {'full_name': gm['sender_name'], 'username': gm['sender_username']},
            'group_name': gm['group_name'],
            'group_id': gm['group_id'],
            'content': gm['content'],
            'timestamp': datetime.strptime(gm['timestamp'], '%Y-%m-%d %H:%M:%S') if ' ' in gm['timestamp'] else datetime.utcnow(),
            'reply_to_id': gm['reply_to_id']
        })

    user_groups = query_db('''
        SELECT g.* FROM groups g
        JOIN group_members gm ON g.id = gm.group_id
        WHERE gm.user_id = ?
    ''', [user['id']])
    if user['role'] in ['admin', 'teacher']:
        created_groups = query_db('SELECT * FROM groups WHERE created_by_id = ?', [user['id']])
        grp_dict = {g['id']: g for g in user_groups}
        for cg in created_groups:
            grp_dict[cg['id']] = cg
        user_groups = list(grp_dict.values())

    all_users = query_db('SELECT * FROM users WHERE id != ?', [user['id']])
    return render_template('messaging.html', dms=dms, group_msgs=group_msgs, user_groups=user_groups, all_users=all_users)

@app.route('/messaging/create_group', methods=['POST'])
def create_group():
    user = get_current_user()
    if not user or user['role'] not in ['admin', 'teacher']:
        flash('فقط مدیر و استادان اجازه ایجاد گروه را دارند.', 'danger')
        return redirect(url_for('messaging'))
    group_name = request.form.get('group_name')
    member_ids = request.form.getlist('members')
    if group_name:
        group_id = execute_db('INSERT INTO groups (name, created_by_id) VALUES (?, ?)', [group_name, user['id']])
        execute_db('INSERT INTO group_members (group_id, user_id) VALUES (?, ?)', [group_id, user['id']])
        for m_id in member_ids:
            execute_db('INSERT INTO group_members (group_id, user_id) VALUES (?, ?)', [group_id, int(m_id)])
        flash('گروه جدید ایجاد شد.', 'success')
    return redirect(url_for('messaging'))

# -----------------------------------------------------------------------------
# Assignments
# -----------------------------------------------------------------------------
@app.route('/assignments', methods=['GET', 'POST'])
def assignments():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        title = request.form.get('title')
        description = request.form.get('description')
        due_date = request.form.get('due_date')
        if title and due_date:
            execute_db('INSERT INTO assignments (title, description, teacher_id, due_date, created_at) VALUES (?, ?, ?, ?, ?)',
                       [title, description, user['id'], due_date, now_str])
            flash('تکلیف جدید ایجاد شد.', 'success')
            return redirect(url_for('assignments'))
    asgns_raw = query_db('''
        SELECT a.*, u.full_name as teacher_name
        FROM assignments a
        JOIN users u ON a.teacher_id = u.id
        ORDER BY a.id DESC
    ''')
    assignments_list = []
    for a in asgns_raw:
        subs_raw = query_db('''
            SELECT s.*, u.full_name as student_name
            FROM submissions s
            JOIN users u ON s.student_id = u.id
            WHERE s.assignment_id = ?
        ''', [a['id']])
        subs = []
        for s in subs_raw:
            subs.append({
                'id': s['id'],
                'student': {'full_name': s['student_name']},
                'content': s['content'],
                'file_path': s['file_path'],
                'grade': s['grade'],
                'feedback': s['feedback']
            })
        assignments_list.append({
            'id': a['id'],
            'title': a['title'],
            'description': a['description'],
            'due_date': a['due_date'],
            'teacher': {'full_name': a['teacher_name']},
            'submissions': subs
        })
    return render_template('assignments.html', assignments=assignments_list)

@app.route('/assignments/submit/<int:assignment_id>', methods=['POST'])
def submit_assignment(assignment_id):
    user = get_current_user()
    if not user or user['role'] != 'student':
        flash('فقط دانش‌آموزان امکان ارسال تکلیف دارند.', 'danger')
        return redirect(url_for('assignments'))
    content = request.form.get('content')
    file = request.files.get('file')
    filename = None
    if file and file.filename != '':
        filename = save_upload(file, folder='assignments')
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    execute_db('INSERT INTO submissions (assignment_id, student_id, content, file_path, submitted_at) VALUES (?, ?, ?, ?, ?)',
               [assignment_id, user['id'], content, filename, now_str])
    flash('تکلیف شما با موفقیت تحویل داده شد.', 'success')
    return redirect(url_for('assignments'))

@app.route('/assignments/grade/<int:submission_id>', methods=['POST'])
def grade_submission(submission_id):
    user = get_current_user()
    if not user or user['role'] not in ['admin', 'teacher']:
        flash('دسترسی غیرمجاز.', 'danger')
        return redirect(url_for('assignments'))
    grade = float(request.form.get('grade', 0))
    feedback = request.form.get('feedback')
    execute_db('UPDATE submissions SET grade = ?, feedback = ? WHERE id = ?', [grade, feedback, submission_id])
    flash('نمره ثبت شد.', 'success')
    return redirect(url_for('assignments'))

# -----------------------------------------------------------------------------
# Handouts
# -----------------------------------------------------------------------------
@app.route('/handouts', methods=['GET', 'POST'])
def handouts():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        title = request.form.get('title')
        description = request.form.get('description')
        file = request.files.get('file')
        if title and file:
            filename = secure_filename(file.filename)
            ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'other'
            file_type = 'pdf' if ext == 'pdf' else ('html' if ext in ['html', 'htm'] else 'other')
            stored = save_upload(file, folder='handouts')
            execute_db('INSERT INTO handouts (title, description, file_path, file_type, uploaded_by_id, uploaded_at) VALUES (?, ?, ?, ?, ?, ?)',
                       [title, description, stored, file_type, user['id'], now_str])
            flash('جزوه با موفقیت بارگذاری شد.', 'success')
            return redirect(url_for('handouts'))
    h_raw = query_db('''
        SELECT h.*, u.full_name as uploader_name
        FROM handouts h
        JOIN users u ON h.uploaded_by_id = u.id
        ORDER BY h.id DESC
    ''')
    handouts_list = []
    for h in h_raw:
        handouts_list.append({
            'id': h['id'],
            'title': h['title'],
            'description': h['description'],
            'file_path': h['file_path'],
            'file_type': h['file_type'],
            'uploaded_by': {'full_name': h['uploader_name']},
            'uploaded_at': datetime.strptime(h['uploaded_at'], '%Y-%m-%d %H:%M:%S') if ' ' in h['uploaded_at'] else datetime.utcnow()
        })
    return render_template('handouts.html', handouts=handouts_list)

@app.route('/uploads/<path:filename>')
def download_file(filename):
    if filename.startswith('http'):
        return redirect(filename)
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# -----------------------------------------------------------------------------
# Virtual Classrooms
# -----------------------------------------------------------------------------
@app.route('/virtual_classes', methods=['GET', 'POST'])
def virtual_classes():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        title = request.form.get('title')
        platform = request.form.get('platform')
        link = request.form.get('link')
        description = request.form.get('description')
        if title and link:
            execute_db('INSERT INTO virtual_classes (title, platform, link, description, created_by_id) VALUES (?, ?, ?, ?, ?)',
                       [title, platform, link, description, user['id']])
            flash('کلاس مجازی با موفقیت اضافه شد.', 'success')
            return redirect(url_for('virtual_classes'))
    vc_raw = query_db('''
        SELECT v.*, u.full_name as creator_name
        FROM virtual_classes v
        JOIN users u ON v.created_by_id = u.id
        ORDER BY v.id DESC
    ''')
    classes = []
    for v in vc_raw:
        classes.append({
            'id': v['id'],
            'title': v['title'],
            'platform': v['platform'],
            'link': v['link'],
            'description': v['description'],
            'created_by': {'full_name': v['creator_name']}
        })
    return render_template('virtual_classes.html', classes=classes)

# -----------------------------------------------------------------------------
# Online Exams
# -----------------------------------------------------------------------------
@app.route('/exams', methods=['GET', 'POST'])
def exams():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        title = request.form.get('title')
        description = request.form.get('description')
        duration_minutes = int(request.form.get('duration_minutes', 0) or 0)
        record_grade = int(request.form.get('record_grade', 1) or 1)
        negative_marking = float(request.form.get('negative_marking', 0) or 0)
        if title:
            exam_id = execute_db('INSERT INTO exams (title, description, created_by_id, created_at, duration_minutes, record_grade, negative_marking) VALUES (?, ?, ?, ?, ?, ?, ?)',
                                 [title, description, user['id'], now_str, duration_minutes, record_grade, negative_marking])
            qtypes = request.form.getlist('qtype')
            q_texts = request.form.getlist('q_text')
            opt_as = request.form.getlist('opt_a')
            opt_bs = request.form.getlist('opt_b')
            opt_cs = request.form.getlist('opt_c')
            opt_ds = request.form.getlist('opt_d')
            corrects = request.form.getlist('correct')
            q_images = request.files.getlist('q_image')
            for i in range(len(q_texts)):
                if q_texts[i]:
                    qt = qtypes[i] if i < len(qtypes) else 'mcq'
                    img_url = None
                    if i < len(q_images) and q_images[i] and q_images[i].filename != '':
                        img_url = save_upload(q_images[i], folder='exam_questions')
                    if qt == 'tf':
                        execute_db('''INSERT INTO questions (exam_id, qtype, text, option_a, option_b, option_c, option_d, correct_option, image_url)
                                      VALUES (?, 'tf', ?, 'صحیح', 'غلط', '', '', ?, ?)''',
                                   [exam_id, q_texts[i], corrects[i], img_url])
                    else:
                        execute_db('''INSERT INTO questions (exam_id, qtype, text, option_a, option_b, option_c, option_d, correct_option, image_url)
                                      VALUES (?, 'mcq', ?, ?, ?, ?, ?, ?, ?)''',
                                   [exam_id, q_texts[i], opt_as[i], opt_bs[i], opt_cs[i], opt_ds[i], corrects[i], img_url])
            flash('آزمون آنلاین جدید ثبت شد.', 'success')
            return redirect(url_for('exams'))
    exams_raw = query_db('''
        SELECT e.*, u.full_name as creator_name
        FROM exams e
        JOIN users u ON e.created_by_id = u.id
        ORDER BY e.id DESC
    ''')
    exams_list = []
    for e in exams_raw:
        questions = query_db('SELECT * FROM questions WHERE exam_id = ?', [e['id']])
        exams_list.append({
            'id': e['id'],
            'title': e['title'],
            'description': e['description'],
            'duration_minutes': e['duration_minutes'] if 'duration_minutes' in e.keys() else 0,
            'record_grade': e['record_grade'] if 'record_grade' in e.keys() else 1,
            'negative_marking': e['negative_marking'] if 'negative_marking' in e.keys() else 0,
            'created_by': {'full_name': e['creator_name']},
            'questions': questions
        })
    user_results = {}
    if user['role'] == 'student':
        res_raw = query_db('SELECT * FROM exam_results WHERE student_id = ?', [user['id']])
        for r in res_raw:
            user_results[r['exam_id']] = r
    return render_template('exams.html', exams=exams_list, user_results=user_results)

@app.route('/exams/take/<int:exam_id>', methods=['GET', 'POST'])
def take_exam(exam_id):
    user = get_current_user()
    if not user or user['role'] != 'student':
        flash('فقط دانش‌آموزان مجاز به شرکت در آزمون هستند.', 'danger')
        return redirect(url_for('exams'))
    exam_raw = query_db('SELECT * FROM exams WHERE id = ?', [exam_id], one=True)
    if not exam_raw:
        flash('آزمون یافت نشد.', 'danger')
        return redirect(url_for('exams'))
    existing = query_db('SELECT * FROM exam_results WHERE exam_id = ? AND student_id = ?', [exam_id, user['id']], one=True)
    if existing:
        flash('شما قبلاً در این آزمون شرکت کرده‌اید.', 'info')
        return redirect(url_for('exams'))
    questions = query_db('SELECT * FROM questions WHERE exam_id = ?', [exam_id])
    if request.method == 'POST':
        score = 0
        total = len(questions)
        neg = float(exam_raw['negative_marking'] or 0) if 'negative_marking' in exam_raw.keys() else 0
        for q in questions:
            ans = request.form.get(f'q_{q["id"]}')
            if ans:
                if ans == q['correct_option']:
                    score += 1
                elif neg > 0:
                    score -= neg
        score = max(score, 0)
        scaled_score = (score / total) * 20.0 if total > 0 else 0
        now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        execute_db('INSERT INTO exam_results (exam_id, student_id, score, total_questions, submitted_at) VALUES (?, ?, ?, ?, ?)',
                   [exam_id, user['id'], scaled_score, total, now_str])
        if exam_raw['record_grade'] if 'record_grade' in exam_raw.keys() else 1:
            execute_db('INSERT INTO grades (student_id, subject, score, teacher_id, date_recorded, notes) VALUES (?, ?, ?, ?, ?, ?)',
                       [user['id'], f'آزمون: {exam_raw["title"]}', scaled_score, exam_raw['created_by_id'], datetime.utcnow().strftime('%Y-%m-%d'), 'ثبت خودکار از آزمون آنلاین'])
        flash(f'آزمون به پایان رسید. نمره شما: {scaled_score:.2f} از ۲۰', 'success')
        return redirect(url_for('exams'))
    exam = {
        'id': exam_raw['id'],
        'title': exam_raw['title'],
        'description': exam_raw['description'],
        'duration_minutes': exam_raw['duration_minutes'] if 'duration_minutes' in exam_raw.keys() else 0,
        'questions': questions
    }
    return render_template('take_exam.html', exam=exam)

# -----------------------------------------------------------------------------
# Grades
# -----------------------------------------------------------------------------
@app.route('/grades', methods=['GET', 'POST'])
def grades():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        student_id = request.form.get('student_id')
        subject = request.form.get('subject')
        score = float(request.form.get('score', 0))
        max_score = float(request.form.get('max_score', 20))
        notes = request.form.get('notes')
        if student_id and subject:
            execute_db('''
                INSERT INTO grades (student_id, subject, score, max_score, teacher_id, date_recorded, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', [int(student_id), subject, score, max_score, user['id'], datetime.utcnow().strftime('%Y-%m-%d'), notes])
            flash('نمره جدید ثبت گردید.', 'success')
            return redirect(url_for('grades'))
    students = query_db('SELECT * FROM users WHERE role = \'student\'')
    if user['role'] == 'student':
        g_raw = query_db('''
            SELECT g.*, u.full_name as teacher_name
            FROM grades g
            JOIN users u ON g.teacher_id = u.id
            WHERE g.student_id = ?
        ''', [user['id']])
    else:
        g_raw = query_db('''
            SELECT g.*, u1.full_name as student_name, u2.full_name as teacher_name
            FROM grades g
            JOIN users u1 ON g.student_id = u1.id
            JOIN users u2 ON g.teacher_id = u2.id
        ''')
    user_grades = []
    scores = []
    for g in g_raw:
        scores.append(g['score'])
        user_grades.append({
            'id': g['id'],
            'student': {'full_name': g['student_name']} if 'student_name' in g.keys() else None,
            'subject': g['subject'],
            'score': g['score'],
            'max_score': g['max_score'],
            'teacher': {'full_name': g['teacher_name']},
            'date_recorded': g['date_recorded'],
            'notes': g['notes']
        })
    avg_score = (sum(scores) / len(scores)) if scores else 0.0
    return render_template('grades.html', students=students, user_grades=user_grades, avg_score=avg_score)

@app.route('/grades/delete/<int:grade_id>')
def delete_grade(grade_id):
    user = get_current_user()
    if not user or user['role'] not in ['admin', 'teacher']:
        flash('دسترسی غیرمجاز.', 'danger')
        return redirect(url_for('grades'))
    execute_db('DELETE FROM grades WHERE id = ?', [grade_id])
    log_activity(user['id'], 'حذف نمره', f'grade_id={grade_id}')
    flash('نمره از کارنامه حذف شد.', 'info')
    return redirect(url_for('grades'))

# -----------------------------------------------------------------------------
# Attendance
# -----------------------------------------------------------------------------
@app.route('/attendance', methods=['GET', 'POST'])
def attendance():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    if request.method == 'POST' and user['role'] in ['admin', 'teacher']:
        student_id = request.form.get('student_id')
        course_name = request.form.get('course_name')
        status = request.form.get('status')
        att_date = request.form.get('date', datetime.utcnow().strftime('%Y-%m-%d'))
        if student_id and course_name:
            execute_db('''
                INSERT INTO attendance (student_id, course_name, status, date, recorded_by_id)
                VALUES (?, ?, ?, ?, ?)
            ''', [int(student_id), course_name, status, att_date, user['id']])
            flash('حضور و غیاب ثبت شد.', 'success')
            return redirect(url_for('attendance'))
    students = query_db('SELECT * FROM users WHERE role = \'student\'')
    if user['role'] == 'student':
        att_raw = query_db('''
            SELECT a.*, u.full_name as recorder_name
            FROM attendance a
            JOIN users u ON a.recorded_by_id = u.id
            WHERE a.student_id = ?
            ORDER BY a.date DESC
        ''', [user['id']])
    else:
        att_raw = query_db('''
            SELECT a.*, u1.full_name as student_name, u2.full_name as recorder_name
            FROM attendance a
            JOIN users u1 ON a.student_id = u1.id
            JOIN users u2 ON a.recorded_by_id = u2.id
            ORDER BY a.date DESC
        ''')
    records = []
    for r in att_raw:
        records.append({
            'student': {'full_name': r['student_name']} if 'student_name' in r.keys() else None,
            'course_name': r['course_name'],
            'status': r['status'],
            'date': r['date'],
            'recorded_by': {'full_name': r['recorder_name']}
        })
    return render_template('attendance.html', students=students, records=records)

# -----------------------------------------------------------------------------
# Advertisement Banners
# -----------------------------------------------------------------------------
@app.route('/admin/ads', methods=['GET', 'POST'])
@login_required('admin')
def admin_ads():
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    if request.method == 'POST':
        title = request.form.get('title')
        image_url = request.form.get('image_url')
        target_url = request.form.get('target_url')
        html_content = request.form.get('html_content')
        file = request.files.get('image_file')
        if file and file.filename != '':
            image_url = save_upload(file, folder='ads')
        if title:
            execute_db('''
                INSERT INTO advertisements (title, image_url, target_url, html_content, is_active, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
            ''', [title, image_url, target_url, html_content, now_str])
            flash('تبلیغ جدید بارگذاری شد.', 'success')
            return redirect(url_for('admin_ads'))
    ads = query_db('SELECT * FROM advertisements')
    return render_template('ads_management.html', ads=ads)

@app.route('/admin/ads/toggle/<int:ad_id>')
@login_required('admin')
def toggle_ad(ad_id):
    ad = query_db('SELECT * FROM advertisements WHERE id = ?', [ad_id], one=True)
    if ad:
        new_status = 0 if ad['is_active'] else 1
        execute_db('UPDATE advertisements SET is_active = ? WHERE id = ?', [new_status, ad_id])
        flash('وضعیت نمایش تبلیغ تغییر کرد.', 'info')
    return redirect(url_for('admin_ads'))

@app.route('/admin/ads/delete/<int:ad_id>')
@login_required('admin')
def delete_ad(ad_id):
    execute_db('DELETE FROM advertisements WHERE id = ?', [ad_id])
    flash('تبلیغ حذف شد.', 'info')
    return redirect(url_for('admin_ads'))

# -----------------------------------------------------------------------------
# Support Ticket
# -----------------------------------------------------------------------------
@app.route('/support', methods=['GET', 'POST'])
def support():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    if request.method == 'POST':
        subject = request.form.get('subject')
        message = request.form.get('message')
        if subject and message:
            execute_db('INSERT INTO support_tickets (user_id, subject, message, status, created_at) VALUES (?, ?, ?, ?, ?)',
                       [user['id'], subject, message, 'open', now_str])
            flash('پیام شما برای مدیر ارسال شد.', 'success')
            return redirect(url_for('support'))
    if user['role'] == 'admin':
        tickets = query_db('''
            SELECT t.*, u.full_name as user_name, u.username
            FROM support_tickets t JOIN users u ON t.user_id = u.id
            ORDER BY t.id DESC
        ''')
    else:
        tickets = query_db('SELECT * FROM support_tickets WHERE user_id = ? ORDER BY id DESC', [user['id']])
    return render_template('support.html', tickets=tickets)

@app.route('/support/reply/<int:ticket_id>', methods=['POST'])
@login_required('admin')
def support_reply(ticket_id):
    reply = request.form.get('reply')
    execute_db('UPDATE support_tickets SET reply = ?, status = ? WHERE id = ?', [reply, 'answered', ticket_id])
    flash('پاسخ ارسال شد.', 'success')
    return redirect(url_for('support'))

# -----------------------------------------------------------------------------
# AI Assistant
# -----------------------------------------------------------------------------
@app.route('/ai_assistant', methods=['GET', 'POST'])
def ai_assistant():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    answer = None
    question = None
    if request.method == 'POST':
        question = request.form.get('question', '').strip()
        q = question.lower()
        if any(k in q for k in ['آزمون', 'exam', 'تست']):
            answer = 'برای شرکت در آزمون به بخش «آزمون‌های آنلاین» بروید. آزمون‌ها ممکن است زمان‌دار باشند و پس از اتمام زمان به‌صورت خودکار ثبت می‌شوند.'
        elif any(k in q for k in ['تکلیف', 'assignment', 'پروژه']):
            answer = 'برای ارسال تکلیف به بخش «تکالیف» بروید، پاسخ خود را بنویسید یا فایل آپلود کنید و دکمه «تحویل پاسخ» را بزنید.'
        elif any(k in q for k in ['پیام', 'چت', 'گروه']):
            answer = 'در بخش «پیام‌رسان» می‌توانید با انتخاب مخاطب پیام خصوصی بفرستید یا در گروه‌ها پیام بگذارید.'
        elif any(k in q for k in ['نمره', 'کارنامه', 'grade']):
            answer = 'نمرات شما در بخش «نمره‌دهی و کارنامه» قابل مشاهده است. استاد یا ادمین نمرات را ثبت می‌کنند.'
        elif any(k in q for k in ['کلاس', 'مجازی', 'skyroom', 'اسکای']):
            answer = 'لینک کلاس‌های مجازی در بخش «کلاس‌های مجازی» قرار دارد. روی دکمه «ورود به کلاس» کلیک کنید.'
        elif any(k in q for k in ['حضور', 'غیاب', 'attendance']):
            answer = 'وضعیت حضور و غیاب شما در بخش «حضور و غیاب» نمایش داده می‌شود.'
        elif any(k in q for k in ['جزوه', 'فایل', 'pdf', 'handout']):
            answer = 'جزوات و فایل‌های آموزشی در بخش «جزوات» قابل مشاهده و دانلود هستند.'
        elif any(k in q for k in ['رمز', 'ورود', 'login', 'پسورد']):
            answer = 'در صورت فراموشی رمز، از بخش «پشتیبانی» به مدیر پیام دهید.'
        else:
            answer = 'سوال شما ثبت شد. برای راهنمایی دقیق‌تر از بخش «پشتیبانی» به مدیر پیام دهید. همچنین می‌توانید درباره بخش‌های سایت بپرسید: آزمون، تکلیف، پیام‌رسان، نمره، کلاس مجازی، حضور و غیاب، جزوه.'
        execute_db('INSERT INTO ai_chats (user_id, question, answer, created_at) VALUES (?, ?, ?, ?)',
                   [user['id'], question, answer, now_str])
    history = query_db('SELECT * FROM ai_chats WHERE user_id = ? ORDER BY id DESC LIMIT 20', [user['id']])
    return render_template('ai_assistant.html', answer=answer, question=question, history=history)

# -----------------------------------------------------------------------------
# Profile
# -----------------------------------------------------------------------------
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'avatar':
            file = request.files.get('avatar')
            if file and file.filename != '':
                stored = save_upload(file, folder='avatars')
                execute_db('UPDATE users SET avatar_url = ? WHERE id = ?', [stored, user['id']])
                log_activity(user['id'], 'تغییر عکس پروفایل', f'عکس جدید: {stored}')
                flash('عکس پروفایل به‌روزرسانی شد.', 'success')
            return redirect(url_for('profile'))
        elif action == 'password':
            old_pw = request.form.get('old_password')
            new_pw = request.form.get('new_password')
            if old_pw != user['password']:
                flash('رمز عبور فعلی اشتباه است.', 'danger')
            elif not new_pw or len(new_pw) < 4:
                flash('رمز جدید باید حداقل ۴ کاراکتر باشد.', 'warning')
            else:
                execute_db('UPDATE users SET password = ? WHERE id = ?', [new_pw, user['id']])
                log_activity(user['id'], 'تغییر رمز عبور', f'رمز قبلی: {old_pw} → رمز جدید: {new_pw}')
                flash('رمز عبور با موفقیت تغییر کرد.', 'success')
            return redirect(url_for('profile'))
    return render_template('profile.html', user=user)

# -----------------------------------------------------------------------------
# Admin Activity Logs
# -----------------------------------------------------------------------------
@app.route('/admin/logs')
@login_required('admin')
def admin_logs():
    logs_raw = query_db('''
        SELECT l.*, u.full_name as user_name, u.username
        FROM activity_logs l
        JOIN users u ON l.user_id = u.id
        ORDER BY l.id DESC
        LIMIT 200
    ''')
    logs = []
    for r in logs_raw:
        logs.append({
            'id': r['id'],
            'user': {'full_name': r['user_name'], 'username': r['username']},
            'action': r['action'],
            'details': r['details'],
            'created_at': r['created_at']
        })
    return render_template('admin_logs.html', logs=logs)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
