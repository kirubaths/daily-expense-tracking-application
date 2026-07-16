from app import app, db, User, Expense, Budget
from werkzeug.security import generate_password_hash
from datetime import date
import json

EMAIL = 'testing_user@example.com'
PASSWORD = 'TestPass123'

with app.app_context():
    user = User.query.filter_by(email=EMAIL).first()
    if not user:
        user = User(name='Testing User', email=EMAIL, password=generate_password_hash(PASSWORD))
        db.session.add(user)
        db.session.commit()
    else:
        user.password = generate_password_hash(PASSWORD)
        user.name = 'Testing User'
        db.session.commit()
    Expense.query.filter_by(user_id=user.id).delete()
    Budget.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    test_expense = Expense(user_id=user.id, amount=25.50, category='Food', description='Test lunch', date=date.today())
    db.session.add(test_expense)
    db.session.commit()
    exp_id = test_expense.id

client = app.test_client()
outputs = []

r = client.get('/')
outputs.append(('/', r.status_code, 'SpendWise' in r.get_data(as_text=True)))

r = client.get('/register')
outputs.append(('/register GET', r.status_code, 'Register' in r.get_data(as_text=True)))

r = client.post('/login', data={'email': EMAIL, 'password': PASSWORD}, follow_redirects=True)
outputs.append(('/login POST', r.status_code, 'Dashboard' in r.get_data(as_text=True) or 'Good ' in r.get_data(as_text=True)))

r = client.get('/dashboard')
outputs.append(('/dashboard GET', r.status_code, 'Good ' in r.get_data(as_text=True) and 'Remaining Budget' in r.get_data(as_text=True)))

r = client.post('/add-expense', data={
    'amount': '42.75',
    'category': 'Transport',
    'description': 'Test bus fare',
    'date': date.today().isoformat()
}, follow_redirects=True)
outputs.append(('/add-expense POST', r.status_code, 'Expense added successfully!' in r.get_data(as_text=True) and 'Test bus fare' in r.get_data(as_text=True)))

r = client.get('/expenses')
text = r.get_data(as_text=True)
outputs.append(('/expenses GET', r.status_code, 'Test bus fare' in text and 'Test lunch' in text))

r = client.get(f'/expenses/edit/{exp_id}')
outputs.append((f'/expenses/edit/{exp_id} GET', r.status_code, 'Edit Expense' in r.get_data(as_text=True)))

r = client.post(f'/expenses/edit/{exp_id}', data={
    'amount': '30.00',
    'category': 'Food',
    'description': 'Updated lunch',
    'date': date.today().isoformat()
}, follow_redirects=True)
outputs.append((f'/expenses/edit/{exp_id} POST', r.status_code, 'Expense updated successfully!' in r.get_data(as_text=True)))

r = client.post(f'/expenses/delete/{exp_id}', follow_redirects=True)
outputs.append((f'/expenses/delete/{exp_id} POST', r.status_code, 'Expense deleted.' in r.get_data(as_text=True)))

r = client.post('/budget', data={'budget_amount': '500', 'month': date.today().month, 'year': date.today().year}, follow_redirects=True)
outputs.append(('/budget POST', r.status_code, 'Budget saved!' in r.get_data(as_text=True)))

r = client.get('/budget')
outputs.append(('/budget GET', r.status_code, 'Budget' in r.get_data(as_text=True) and '₹500' in r.get_data(as_text=True)))

r = client.post('/profile', data={'action': 'update_profile', 'name': 'Tester Name'}, follow_redirects=True)
outputs.append(('/profile update', r.status_code, 'Profile updated!' in r.get_data(as_text=True)))

r = client.post('/profile', data={'action': 'change_password', 'old_password': PASSWORD, 'new_password': 'NewPass123', 'confirm_password': 'NewPass123'}, follow_redirects=True)
outputs.append(('/profile change password', r.status_code, 'Password changed successfully!' in r.get_data(as_text=True)))

r = client.get('/api/stats')
json_data = None
try:
    json_data = r.get_json()
except Exception:
    json_data = None
outputs.append(('/api/stats', r.status_code, isinstance(json_data, dict) and 'total' in json_data))

r = client.get('/reports')
outputs.append(('/reports GET', r.status_code, 'Reports' in r.get_data(as_text=True)))

r = client.get('/export/csv')
outputs.append(('/export/csv', r.status_code, r.headers.get('Content-Type', '').startswith('text/csv')))

r = client.get('/export/pdf')
outputs.append(('/export/pdf', r.status_code, r.headers.get('Content-Type', '').startswith('application/pdf')))

r = client.get('/logout', follow_redirects=True)
outputs.append(('/logout GET', r.status_code, 'Logged out successfully.' in r.get_data(as_text=True)))

print('TEST RESULTS')
for item in outputs:
    print(item)
