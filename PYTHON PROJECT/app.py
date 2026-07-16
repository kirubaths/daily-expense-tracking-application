"""
SpendWise – Daily Expense Tracker
Main Flask Application
"""

import os
import csv
import json
import io
from datetime import datetime, date, timedelta
from functools import wraps
from flask import (
    Flask, render_template, redirect, url_for, flash, request,
    session, jsonify, send_file, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import func, extract
from dateutil.relativedelta import relativedelta

# ─────────────────────────────────────────────
# App Configuration
# ─────────────────────────────────────────────
app = Flask(__name__)
app.config['SECRET_KEY'] = 'spendwise-secret-key-2024-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5 MB
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please login to access this page.'
login_manager.login_message_category = 'warning'

CATEGORIES = [
    'Food', 'Transport', 'Shopping', 'Education',
    'Entertainment', 'Medical', 'Bills', 'Others'
]

# ─────────────────────────────────────────────
# Database Models
# ─────────────────────────────────────────────

class User(db.Model, UserMixin):
    """User account model."""
    __tablename__ = 'users'
    id           = db.Column(db.Integer, primary_key=True)
    name         = db.Column(db.String(100), nullable=False)
    email        = db.Column(db.String(150), unique=True, nullable=False)
    password     = db.Column(db.String(255), nullable=False)
    avatar       = db.Column(db.String(255), default='default.png')
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    expenses     = db.relationship('Expense', backref='user', lazy=True, cascade='all, delete-orphan')
    budgets      = db.relationship('Budget',  backref='user', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<User {self.email}>'


class Expense(db.Model):
    """Individual expense record."""
    __tablename__ = 'expenses'
    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    amount      = db.Column(db.Float, nullable=False)
    category    = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(255), default='')
    date        = db.Column(db.Date, nullable=False, default=date.today)
    receipt     = db.Column(db.String(255), default=None)  # uploaded receipt image
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at  = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id':          self.id,
            'amount':      self.amount,
            'category':    self.category,
            'description': self.description,
            'date':        self.date.strftime('%Y-%m-%d'),
            'receipt':     self.receipt,
        }


class Budget(db.Model):
    """Monthly budget for a user."""
    __tablename__ = 'budgets'
    id      = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    month   = db.Column(db.Integer, nullable=False)   # 1-12
    year    = db.Column(db.Integer, nullable=False)
    amount  = db.Column(db.Float,   nullable=False, default=0.0)
    __table_args__ = (db.UniqueConstraint('user_id', 'month', 'year'),)

    def __repr__(self):
        return f'<Budget {self.year}-{self.month}: {self.amount}>'


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_month_budget(user_id, month=None, year=None):
    """Return the Budget row for a given month/year, or None."""
    if month is None:
        month = date.today().month
    if year is None:
        year = date.today().year
    return Budget.query.filter_by(user_id=user_id, month=month, year=year).first()


def monthly_spent(user_id, month=None, year=None):
    """Return total amount spent in a given month."""
    if month is None:
        month = date.today().month
    if year is None:
        year = date.today().year
    result = db.session.query(func.sum(Expense.amount)).filter(
        Expense.user_id == user_id,
        extract('month', Expense.date) == month,
        extract('year',  Expense.date) == year,
    ).scalar()
    return result or 0.0


def today_spent(user_id):
    result = db.session.query(func.sum(Expense.amount)).filter(
        Expense.user_id == user_id,
        Expense.date == date.today()
    ).scalar()
    return result or 0.0


def total_spent(user_id):
    result = db.session.query(func.sum(Expense.amount)).filter(
        Expense.user_id == user_id
    ).scalar()
    return result or 0.0


# ─────────────────────────────────────────────
# Context processor – inject categories & dark-mode into every template
# ─────────────────────────────────────────────
@app.context_processor
def inject_globals():
    return dict(
        categories=CATEGORIES,
        dark_mode=session.get('dark_mode', False),
        current_year=date.today().year,
    )


# ─────────────────────────────────────────────
# Public Routes
# ─────────────────────────────────────────────

@app.route('/')
def index():
    """Home / landing page."""
    return render_template('index.html')


@app.route('/toggle-dark-mode', methods=['POST'])
def toggle_dark_mode():
    session['dark_mode'] = not session.get('dark_mode', False)
    return jsonify({'dark_mode': session['dark_mode']})


# ─────────────────────────────────────────────
# Authentication
# ─────────────────────────────────────────────

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        # --- Validations ---
        error = None
        if not name or not email or not password:
            error = 'All fields are required.'
        elif len(password) < 6:
            error = 'Password must be at least 6 characters.'
        elif password != confirm:
            error = 'Passwords do not match.'
        elif User.query.filter_by(email=email).first():
            error = 'Email already registered.'

        if error:
            flash(error, 'danger')
            return render_template('register.html', name=name, email=email)

        user = User(
            name=name,
            email=email,
            password=generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))

        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            login_user(user, remember=remember)
            flash(f'Welcome back, {user.name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid email or password.', 'danger')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('index'))


# ─────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    uid       = current_user.id
    today     = date.today()
    now_hour  = datetime.now().hour
    now_date  = today.strftime('%d %b %Y')
    budget    = get_month_budget(uid)
    b_amount  = budget.amount if budget else 0.0
    m_spent   = monthly_spent(uid)
    t_spent   = today_spent(uid)
    total     = total_spent(uid)
    remaining = max(b_amount - m_spent, 0)

    # Category breakdown for this month
    cat_data = db.session.query(
        Expense.category, func.sum(Expense.amount)
    ).filter(
        Expense.user_id == uid,
        extract('month', Expense.date) == today.month,
        extract('year',  Expense.date) == today.year,
    ).group_by(Expense.category).all()
    cat_labels  = [r[0] for r in cat_data]
    cat_amounts = [round(r[1], 2) for r in cat_data]

    # Last 7 days daily totals
    days, day_totals = [], []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        total_day = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == uid, Expense.date == d
        ).scalar() or 0.0
        days.append(d.strftime('%a'))
        day_totals.append(round(total_day, 2))

    # Recent 5 expenses
    recent = Expense.query.filter_by(user_id=uid).order_by(Expense.date.desc(), Expense.created_at.desc()).limit(5).all()

    # Top category
    top_cat = cat_labels[cat_amounts.index(max(cat_amounts))] if cat_amounts else 'N/A'

    over_budget = m_spent > b_amount > 0

    return render_template('dashboard.html',
        budget=b_amount, monthly_spent=m_spent, today_spent=t_spent,
        total_spent=total, remaining=remaining,
        now_hour=now_hour, now_date=now_date,
        cat_labels=json.dumps(cat_labels),
        cat_amounts=json.dumps(cat_amounts),
        days=json.dumps(days), day_totals=json.dumps(day_totals),
        recent=recent, top_cat=top_cat, over_budget=over_budget,
    )


# ─────────────────────────────────────────────
# Add Expense
# ─────────────────────────────────────────────

@app.route('/add-expense', methods=['GET', 'POST'])
@login_required
def add_expense():
    if request.method == 'POST':
        amount      = request.form.get('amount', '').strip()
        category    = request.form.get('category', '')
        description = request.form.get('description', '').strip()
        exp_date    = request.form.get('date', '')
        receipt_fn  = None

        # Validate
        error = None
        try:
            amount = float(amount)
            if amount <= 0:
                raise ValueError
        except (ValueError, TypeError):
            error = 'Please enter a valid positive amount.'

        if not category or category not in CATEGORIES:
            error = 'Please select a valid category.'

        try:
            exp_date = datetime.strptime(exp_date, '%Y-%m-%d').date()
        except ValueError:
            error = 'Please enter a valid date.'

        # Receipt upload
        if 'receipt' in request.files:
            file = request.files['receipt']
            if file and file.filename and allowed_file(file.filename):
                filename  = secure_filename(f"{current_user.id}_{int(datetime.utcnow().timestamp())}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                receipt_fn = filename

        if error:
            flash(error, 'danger')
            return render_template('add_expense.html',
                form_data=request.form, today=date.today().isoformat())

        expense = Expense(
            user_id=current_user.id, amount=amount, category=category,
            description=description, date=exp_date, receipt=receipt_fn
        )
        db.session.add(expense)
        db.session.commit()
        flash('Expense added successfully!', 'success')

        # Check budget warning
        m_spent = monthly_spent(current_user.id)
        budget  = get_month_budget(current_user.id)
        if budget and budget.amount > 0 and m_spent > budget.amount:
            flash(f'⚠️ You have exceeded your monthly budget of ₹{budget.amount:,.2f}!', 'warning')
        elif budget and budget.amount > 0 and m_spent >= 0.9 * budget.amount:
            flash(f'⚠️ You have used 90% of your monthly budget!', 'warning')

        return redirect(url_for('expense_history'))

    return render_template('add_expense.html', today=date.today().isoformat())


# ─────────────────────────────────────────────
# Expense History
# ─────────────────────────────────────────────

@app.route('/expenses')
@login_required
def expense_history():
    page     = request.args.get('page', 1, type=int)
    search   = request.args.get('search', '')
    category = request.args.get('category', '')
    from_dt  = request.args.get('from_date', '')
    to_dt    = request.args.get('to_date', '')

    query = Expense.query.filter_by(user_id=current_user.id)

    if search:
        query = query.filter(Expense.description.ilike(f'%{search}%'))
    if category and category in CATEGORIES:
        query = query.filter_by(category=category)
    if from_dt:
        try:
            query = query.filter(Expense.date >= datetime.strptime(from_dt, '%Y-%m-%d').date())
        except ValueError:
            pass
    if to_dt:
        try:
            query = query.filter(Expense.date <= datetime.strptime(to_dt, '%Y-%m-%d').date())
        except ValueError:
            pass

    expenses   = query.order_by(Expense.date.desc(), Expense.created_at.desc()).paginate(page=page, per_page=10)
    total_shown = query.with_entities(func.sum(Expense.amount)).scalar() or 0

    return render_template('expenses.html',
        expenses=expenses, search=search, category=category,
        from_date=from_dt, to_date=to_dt, total_shown=total_shown
    )


@app.route('/expenses/edit/<int:expense_id>', methods=['GET', 'POST'])
@login_required
def edit_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        try:
            expense.amount      = float(request.form['amount'])
            expense.category    = request.form['category']
            expense.description = request.form.get('description', '')
            expense.date        = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
        except (ValueError, KeyError):
            flash('Invalid data. Please check the form.', 'danger')
            return render_template('edit_expense.html', expense=expense)

        if 'receipt' in request.files:
            file = request.files['receipt']
            if file and file.filename and allowed_file(file.filename):
                filename = secure_filename(f"{current_user.id}_{int(datetime.utcnow().timestamp())}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                expense.receipt = filename

        db.session.commit()
        flash('Expense updated successfully!', 'success')
        return redirect(url_for('expense_history'))

    return render_template('edit_expense.html', expense=expense)


@app.route('/expenses/delete/<int:expense_id>', methods=['POST'])
@login_required
def delete_expense(expense_id):
    expense = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()
    db.session.delete(expense)
    db.session.commit()
    flash('Expense deleted.', 'info')
    return redirect(url_for('expense_history'))


# ─────────────────────────────────────────────
# Budget Management
# ─────────────────────────────────────────────

@app.route('/budget', methods=['GET', 'POST'])
@login_required
def budget():
    today = date.today()

    if request.method == 'POST':
        try:
            amount = float(request.form['budget_amount'])
            month  = int(request.form.get('month', today.month))
            year   = int(request.form.get('year',  today.year))
        except (ValueError, KeyError):
            flash('Invalid budget amount.', 'danger')
            return redirect(url_for('budget'))

        existing = Budget.query.filter_by(
            user_id=current_user.id, month=month, year=year
        ).first()
        if existing:
            existing.amount = amount
        else:
            db.session.add(Budget(user_id=current_user.id, month=month, year=year, amount=amount))
        db.session.commit()
        flash('Budget saved!', 'success')
        return redirect(url_for('budget'))

    # List budgets for past 6 months + next month
    budgets_list = []
    for i in range(-1, 6):
        d = today - relativedelta(months=i)
        bgt = get_month_budget(current_user.id, d.month, d.year)
        spent = monthly_spent(current_user.id, d.month, d.year)
        budgets_list.append({
            'month': d.month, 'year': d.year,
            'label': d.strftime('%B %Y'),
            'budget': bgt.amount if bgt else 0,
            'spent': round(spent, 2),
            'pct': round((spent / bgt.amount * 100) if bgt and bgt.amount > 0 else 0, 1),
        })

    current_budget = get_month_budget(current_user.id)
    return render_template('budget.html',
        budgets=budgets_list, current_budget=current_budget,
        this_month=today.month, this_year=today.year,
        months=[(i, datetime(2000, i, 1).strftime('%B')) for i in range(1, 13)],
        years=list(range(today.year - 2, today.year + 3)),
    )


# ─────────────────────────────────────────────
# Reports & Analytics
# ─────────────────────────────────────────────

@app.route('/reports')
@login_required
def reports():
    today  = date.today()
    uid    = current_user.id
    period = request.args.get('period', 'monthly')

    # ── Daily (last 30 days) ──
    daily_labels, daily_data = [], []
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        s = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == uid, Expense.date == d
        ).scalar() or 0
        daily_labels.append(d.strftime('%d %b'))
        daily_data.append(round(s, 2))

    # ── Weekly (last 8 weeks) ──
    week_labels, week_data = [], []
    for i in range(7, -1, -1):
        start = today - timedelta(weeks=i+1) + timedelta(days=1 - today.weekday())
        end   = start + timedelta(days=6)
        s = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == uid,
            Expense.date.between(start, end)
        ).scalar() or 0
        week_labels.append(f'W{8-i}')
        week_data.append(round(s, 2))

    # ── Monthly (last 12 months) ──
    month_labels, month_data = [], []
    for i in range(11, -1, -1):
        d = today - relativedelta(months=i)
        s = monthly_spent(uid, d.month, d.year)
        month_labels.append(d.strftime('%b %y'))
        month_data.append(round(s, 2))

    # ── Category breakdown (this month) ──
    cat_rows = db.session.query(
        Expense.category, func.sum(Expense.amount), func.count(Expense.id)
    ).filter(
        Expense.user_id == uid,
        extract('month', Expense.date) == today.month,
        extract('year',  Expense.date) == today.year,
    ).group_by(Expense.category).order_by(func.sum(Expense.amount).desc()).all()
    cat_labels  = [r[0] for r in cat_rows]
    cat_amounts = [round(r[1], 2) for r in cat_rows]
    cat_counts  = [r[2] for r in cat_rows]

    # ── Stats ──
    month_total = monthly_spent(uid)
    avg_daily   = round(month_total / today.day, 2)
    max_day_row = db.session.query(
        Expense.date, func.sum(Expense.amount)
    ).filter(
        Expense.user_id == uid,
        extract('month', Expense.date) == today.month,
        extract('year',  Expense.date) == today.year,
    ).group_by(Expense.date).order_by(func.sum(Expense.amount).desc()).first()
    highest_day = max_day_row[0].strftime('%d %b') if max_day_row else 'N/A'
    highest_day_amt = round(max_day_row[1], 2) if max_day_row else 0

    return render_template('reports.html',
        daily_labels=json.dumps(daily_labels),
        daily_data=json.dumps(daily_data),
        week_labels=json.dumps(week_labels),
        week_data=json.dumps(week_data),
        month_labels=json.dumps(month_labels),
        month_data=json.dumps(month_data),
        cat_labels=json.dumps(cat_labels),
        cat_amounts=json.dumps(cat_amounts),
        cat_counts=cat_counts, cat_rows=list(zip(cat_labels, cat_amounts, cat_counts)),
        month_total=month_total, avg_daily=avg_daily,
        highest_day=highest_day, highest_day_amt=highest_day_amt,
        period=period,
    )


# ─────────────────────────────────────────────
# Profile
# ─────────────────────────────────────────────

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'update_profile':
            name = request.form.get('name', '').strip()
            if not name:
                flash('Name cannot be empty.', 'danger')
            else:
                current_user.name = name
                # Avatar upload
                if 'avatar' in request.files:
                    file = request.files['avatar']
                    if file and file.filename and allowed_file(file.filename):
                        filename = secure_filename(f"avatar_{current_user.id}_{file.filename}")
                        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                        current_user.avatar = filename
                db.session.commit()
                flash('Profile updated!', 'success')

        elif action == 'change_password':
            old_pw  = request.form.get('old_password', '')
            new_pw  = request.form.get('new_password', '')
            confirm = request.form.get('confirm_password', '')
            if not check_password_hash(current_user.password, old_pw):
                flash('Current password is incorrect.', 'danger')
            elif len(new_pw) < 6:
                flash('New password must be at least 6 characters.', 'danger')
            elif new_pw != confirm:
                flash('New passwords do not match.', 'danger')
            else:
                current_user.password = generate_password_hash(new_pw)
                db.session.commit()
                flash('Password changed successfully!', 'success')

        return redirect(url_for('profile'))

    # Stats for profile page
    uid         = current_user.id
    total_exps  = Expense.query.filter_by(user_id=uid).count()
    total_amt   = total_spent(uid)
    month_amt   = monthly_spent(uid)
    member_since = current_user.created_at.strftime('%B %Y')

    return render_template('profile.html',
        total_expenses=total_exps, total_amount=total_amt,
        month_amount=month_amt, member_since=member_since,
    )


# ─────────────────────────────────────────────
# Export
# ─────────────────────────────────────────────

@app.route('/export/csv')
@login_required
def export_csv():
    """Export all user expenses to CSV."""
    expenses = Expense.query.filter_by(user_id=current_user.id).order_by(Expense.date.desc()).all()
    output   = io.StringIO()
    writer   = csv.writer(output)
    writer.writerow(['Date', 'Category', 'Amount (₹)', 'Description'])
    for e in expenses:
        writer.writerow([e.date.strftime('%Y-%m-%d'), e.category, f'{e.amount:.2f}', e.description])
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode()),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'spendwise_expenses_{date.today()}.csv'
    )


@app.route('/export/pdf')
@login_required
def export_pdf():
    """Export monthly expense report to PDF using ReportLab."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm

    today    = date.today()
    uid      = current_user.id
    expenses = Expense.query.filter(
        Expense.user_id == uid,
        extract('month', Expense.date) == today.month,
        extract('year',  Expense.date) == today.year,
    ).order_by(Expense.date).all()

    buffer = io.BytesIO()
    doc    = SimpleDocTemplate(buffer, pagesize=A4,
                               rightMargin=2*cm, leftMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('Title', parent=styles['Title'],
                                 fontSize=20, spaceAfter=12, textColor=colors.HexColor('#4f46e5'))
    elements = [
        Paragraph('SpendWise – Expense Report', title_style),
        Paragraph(f'{current_user.name} | {today.strftime("%B %Y")}', styles['Normal']),
        Spacer(1, 0.5*cm),
    ]

    data = [['Date', 'Category', 'Description', 'Amount (₹)']]
    total = 0
    for e in expenses:
        data.append([e.date.strftime('%d %b'), e.category, e.description or '—', f'{e.amount:,.2f}'])
        total += e.amount
    data.append(['', '', 'TOTAL', f'{total:,.2f}'])

    table = Table(data, colWidths=[3*cm, 4*cm, 8*cm, 3*cm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4f46e5')),
        ('TEXTCOLOR',  (0, 0), (-1, 0), colors.white),
        ('FONTNAME',   (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',   (0, 0), (-1, 0), 10),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#f5f3ff')]),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e0e7ff')),
        ('FONTNAME',   (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('GRID',       (0, 0), (-1, -1), 0.5, colors.HexColor('#c4b5fd')),
        ('ALIGN',      (3, 0), (3, -1), 'RIGHT'),
        ('PADDING',    (0, 0), (-1, -1), 6),
    ]))
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)

    return send_file(
        buffer, mimetype='application/pdf',
        as_attachment=True,
        download_name=f'spendwise_report_{today.strftime("%Y_%m")}.pdf'
    )


# ─────────────────────────────────────────────
# API endpoints (AJAX)
# ─────────────────────────────────────────────

@app.route('/api/stats')
@login_required
def api_stats():
    uid   = current_user.id
    today = date.today()
    return jsonify({
        'total':    round(total_spent(uid), 2),
        'today':    round(today_spent(uid), 2),
        'monthly':  round(monthly_spent(uid), 2),
        'budget':   get_month_budget(uid).amount if get_month_budget(uid) else 0,
    })


# ─────────────────────────────────────────────
# App Init
# ─────────────────────────────────────────────

with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True, port=5000)