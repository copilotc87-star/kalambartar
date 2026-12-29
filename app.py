import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, g, send_from_directory
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'super-secret-lms-key-0147')
DATABASE = os.path.join(app.root_path, 'lms.db')

UPLOAD_FOLDER = os.path.join(app.root_path, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# -----------------------------------------------------------------------------
# Database Connection Helpers
# -----------------------------------------------------------------------------
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id

# -----------------------------------------------------------------------------
# Initial DB Schema Setup
# -----------------------------------------------------------------------------
def init_db():
    with app.app_context():
        db = get_db()
        # Users Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                full_name TEXT NOT NULL
            )
        ''')
        # Groups Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_by_id INTEGER NOT NULL
            )
        ''')
        # Group Members Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS group_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL
            )
        ''')
        # Messages Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER,
                group_id INTEGER,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                is_group INTEGER DEFAULT 0
            )
        ''')
        # Assignments Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                teacher_id INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        # Submissions Table
        db.execute('''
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
        # Handouts Table
        db.execute('''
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
        # Virtual Classes Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS virtual_classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                platform TEXT NOT NULL,
                link TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL
            )
        ''')
        # Exams Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                created_by_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        # Questions Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL,
                correct_option TEXT NOT NULL
            )
        ''')
        # Exam Results Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS exam_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                score REAL NOT NULL,
                total_questions INTEGER NOT NULL,
                submitted_at TEXT NOT NULL
            )
        ''')
        # Grades Table
        db.execute('''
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
        # Attendance Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_name TEXT NOT NULL,
                status TEXT NOT NULL,
                date TEXT NOT NULL,
                recorded_by_id INTEGER NOT NULL
            )
        ''')
        # Advertisements Table
        db.execute('''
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
        db.commit()

        # Seed Default Admin if missing
        admin = query_db('SELECT * FROM users WHERE username = ?', ['admin'], one=True)
        if not admin:
            execute_db('INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)',
                       ['admin', '0147', 'admin', 'مدیر ارشد سامانه'])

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
    ads = query_db('SELECT * FROM advertisements WHERE is_active = 1')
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
    
    student_count = query_db('SELECT COUNT(*) as c FROM users WHERE role = "student"', one=True)['c']
    teacher_count = query_db('SELECT COUNT(*) as c FROM users WHERE role = "teacher"', one=True)['c']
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

        existing = query_db('SELECT * FROM users WHERE username = ?', [username], one=True)
        if existing:
            flash('این نام کاربری قبلاً ثبت شده است.', 'warning')
        else:
            execute_db('INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)',
                       [username, password, role, full_name])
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
    flash('کاربر حذف شد.', 'info')
    return redirect(url_for('admin_users'))

# -----------------------------------------------------------------------------
# Admin Special Monitor Feature: View ALL Messages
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
    
    # Structure data for template
    messages = []
    for r in all_msgs_raw:
        messages.append({
            'sender': {'full_name': r['sender_name'], 'username': r['sender_username']},
            'receiver': {'full_name': r['receiver_name'], 'username': r['receiver_username']} if r['receiver_id'] else None,
            'group': {'name': r['group_name']} if r['group_id'] else None,
            'is_group': bool(r['is_group']),
            'content': r['content'],
            'timestamp': datetime.strptime(r['timestamp'], '%Y-%m-%d %H:%M:%S') if ' ' in r['timestamp'] else datetime.utcnow()
        })

    return render_template('admin_messages.html', messages=messages)

# -----------------------------------------------------------------------------
# Messaging & Group Chat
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

        if msg_type == 'dm':
            receiver_id = request.form.get('receiver_id')
            if receiver_id and content:
                execute_db('INSERT INTO messages (sender_id, receiver_id, content, timestamp, is_group) VALUES (?, ?, ?, ?, 0)',
                           [user['id'], int(receiver_id), content, now_str])
                flash('پیام با موفقیت ارسال شد.', 'success')
        elif msg_type == 'group':
            group_id = request.form.get('group_id')
            if group_id and content:
                execute_db('INSERT INTO messages (sender_id, group_id, content, timestamp, is_group) VALUES (?, ?, ?, ?, 1)',
                           [user['id'], int(group_id), content, now_str])
                flash('پیام گروهی ارسال شد.', 'success')
        return redirect(url_for('messaging'))

    dms_raw = query_db('''
        SELECT m.*, u1.full_name as sender_name, u2.full_name as receiver_name
        FROM messages m
        JOIN users u1 ON m.sender_id = u1.id
        JOIN users u2 ON m.receiver_id = u2.id
        WHERE m.is_group = 0 AND (m.sender_id = ? OR m.receiver_id = ?)
        ORDER BY m.id ASC
    ''', [user['id'], user['id']])

    dms = []
    for d in dms_raw:
        dms.append({
            'sender_id': d['sender_id'],
            'sender': {'full_name': d['sender_name']},
            'receiver': {'full_name': d['receiver_name']},
            'content': d['content'],
            'timestamp': datetime.strptime(d['timestamp'], '%Y-%m-%d %H:%M:%S') if ' ' in d['timestamp'] else datetime.utcnow()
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
    return render_template('messaging.html', dms=dms, user_groups=user_groups, all_users=all_users)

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
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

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
# Handouts (PDF, HTML, etc.)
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

            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)

            execute_db('INSERT INTO handouts (title, description, file_path, file_type, uploaded_by_id, uploaded_at) VALUES (?, ?, ?, ?, ?, ?)',
                       [title, description, filename, file_type, user['id'], now_str])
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

@app.route('/uploads/<filename>')
def download_file(filename):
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
        if title:
            exam_id = execute_db('INSERT INTO exams (title, description, created_by_id, created_at) VALUES (?, ?, ?, ?)',
                                 [title, description, user['id'], now_str])

            q_texts = request.form.getlist('q_text')
            opt_as = request.form.getlist('opt_a')
            opt_bs = request.form.getlist('opt_b')
            opt_cs = request.form.getlist('opt_c')
            opt_ds = request.form.getlist('opt_d')
            corrects = request.form.getlist('correct')

            for i in range(len(q_texts)):
                if q_texts[i]:
                    execute_db('''
                        INSERT INTO questions (exam_id, text, option_a, option_b, option_c, option_d, correct_option)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', [exam_id, q_texts[i], opt_as[i], opt_bs[i], opt_cs[i], opt_ds[i], corrects[i]])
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
        for q in questions:
            ans = request.form.get(f'q_{q["id"]}')
            if ans == q['correct_option']:
                score += 1

        scaled_score = (score / total) * 20.0 if total > 0 else 0
        now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')

        execute_db('INSERT INTO exam_results (exam_id, student_id, score, total_questions, submitted_at) VALUES (?, ?, ?, ?, ?)',
                   [exam_id, user['id'], scaled_score, total, now_str])

        execute_db('INSERT INTO grades (student_id, subject, score, teacher_id, date_recorded, notes) VALUES (?, ?, ?, ?, ?, ?)',
                   [user['id'], f'آزمون: {exam_raw["title"]}', scaled_score, exam_raw['created_by_id'], datetime.utcnow().strftime('%Y-%m-%d'), 'ثبت خودکار از آزمون آنلاین'])

        flash(f'آزمون به پایان رسید. نمره شما: {scaled_score:.2f} از ۲۰', 'success')
        return redirect(url_for('exams'))

    exam = {
        'id': exam_raw['id'],
        'title': exam_raw['title'],
        'description': exam_raw['description'],
        'questions': questions
    }
    return render_template('take_exam.html', exam=exam)

# -----------------------------------------------------------------------------
# Report Cards & Grading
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

    students = query_db('SELECT * FROM users WHERE role = "student"')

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

    students = query_db('SELECT * FROM users WHERE role = "student"')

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

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
