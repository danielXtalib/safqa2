"""
SAFQA (صفقة) - Group Buying Deals Platform
Flask Monolith Application
"""

import os
import sqlite3
import json
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for, 
    flash, session, jsonify, g
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev_only_change_me")
# For Render: set SAFQA_DB_PATH to a persistent disk path (e.g. /var/data/safqa.db)
app.config["DATABASE"] = os.environ.get("SAFQA_DB_PATH", "safqa.db")

# ============================================================
# DATABASE HELPERS
# ============================================================

def get_db():
    """Get database connection."""
    if 'db' not in g:
        g.db = sqlite3.connect(
            app.config['DATABASE'],
            detect_types=sqlite3.PARSE_DECLTYPES
        )
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(error):
    """Close database connection."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    """Query database and return results."""
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    """Execute database query."""
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    lastrowid = cur.lastrowid
    cur.close()
    return lastrowid

# ============================================================
# AUTH DECORATORS
# ============================================================

def login_required(f):
    """Decorator to require login."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'error': 'login_required', 'message': 'يجب تسجيل الدخول أولاً'}), 401
            flash('يجب تسجيل الدخول أولاً', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

def get_current_user():
    """Get current logged in user."""
    if 'user_id' in session:
        return query_db('SELECT * FROM users WHERE id = ?', [session['user_id']], one=True)
    return None

# ============================================================
# CONTEXT PROCESSORS
# ============================================================

@app.context_processor
def inject_globals():
    """Inject global variables into templates."""
    user = get_current_user()
    
    # Get stats
    stats = {
        'total_users': query_db('SELECT COUNT(*) as count FROM users', one=True)['count'],
        'active_deals': query_db('SELECT COUNT(*) as count FROM campaigns WHERE status = "active"', one=True)['count'],
        'completed_deals': query_db('SELECT COUNT(*) as count FROM campaigns WHERE status = "success"', one=True)['count'],
        'total_savings': 847500  # Mock realistic savings in LYD
    }
    
    # Get categories
    categories = query_db('SELECT DISTINCT category FROM products ORDER BY category')
    
    return {
        'current_user': user,
        'stats': stats,
        'categories': [c['category'] for c in categories],
        'now': datetime.now()
    }

# ============================================================
# ROUTES - PAGES
# ============================================================

@app.route('/')
def index():
    """Home page."""
    # Get hot deals
    hot_deals = query_db('''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active" AND p.is_hot = 1
        ORDER BY c.deadline ASC 
        LIMIT 6
    ''')
    
    # Get all active deals
    all_deals = query_db('''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active"
        ORDER BY c.created_at DESC
        LIMIT 12
    ''')
    
    # Get categories with counts
    categories_with_counts = query_db('''
        SELECT p.category, COUNT(*) as count 
        FROM products p 
        JOIN campaigns c ON p.id = c.product_id 
        WHERE c.status = "active"
        GROUP BY p.category
    ''')
    
    return render_template('index.html', 
                          hot_deals=hot_deals, 
                          all_deals=all_deals,
                          categories_with_counts=categories_with_counts)

@app.route('/hot-deals')
def hot_deals():
    """Hot deals page."""
    deals = query_db('''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active" AND p.is_hot = 1
        ORDER BY discount DESC
    ''')
    
    return render_template('hot_deals.html', deals=deals)

@app.route('/categories')
def categories():
    """Categories page."""
    category = request.args.get('category', '')
    sort = request.args.get('sort', 'newest')
    search = request.args.get('search', '')
    
    # Build query
    query = '''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active"
    '''
    params = []
    
    if category:
        query += ' AND p.category = ?'
        params.append(category)
    
    if search:
        query += ' AND (p.name LIKE ? OR p.description LIKE ?)'
        params.extend([f'%{search}%', f'%{search}%'])
    
    # Sorting
    if sort == 'ending_soon':
        query += ' ORDER BY c.deadline ASC'
    elif sort == 'highest_discount':
        query += ' ORDER BY discount DESC'
    elif sort == 'most_joined':
        query += ' ORDER BY c.current DESC'
    else:  # newest
        query += ' ORDER BY c.created_at DESC'
    
    deals = query_db(query, params)
    
    # Get all categories
    all_categories = query_db('SELECT DISTINCT category FROM products ORDER BY category')
    
    return render_template('categories.html', 
                          deals=deals, 
                          all_categories=[c['category'] for c in all_categories],
                          current_category=category,
                          current_sort=sort,
                          search_query=search)

@app.route('/deal/<int:deal_id>')
def deal_detail(deal_id):
    """Deal detail page."""
    deal = query_db('''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.specs_json, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.id = ?
    ''', [deal_id], one=True)
    
    if not deal:
        flash('الصفقة غير موجودة', 'error')
        return redirect(url_for('index'))
    
    # Check if user already joined
    user_joined = False
    if 'user_id' in session:
        participant = query_db(
            'SELECT * FROM participants WHERE campaign_id = ? AND user_id = ?',
            [deal_id, session['user_id']], one=True
        )
        user_joined = participant is not None
    
    # Get related deals
    related_deals = query_db('''
        SELECT c.*, p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active" AND c.id != ? AND p.category = ?
        ORDER BY RANDOM()
        LIMIT 4
    ''', [deal_id, deal['category']])
    
    # Parse specs
    specs = json.loads(deal['specs_json']) if deal['specs_json'] else {}
    
    return render_template('deal_detail.html', 
                          deal=deal, 
                          specs=specs,
                          user_joined=user_joined,
                          related_deals=related_deals)

@app.route('/product/<int:product_id>')
def product_detail(product_id):
    """Product detail page."""
    product = query_db('SELECT * FROM products WHERE id = ?', [product_id], one=True)
    
    if not product:
        flash('المنتج غير موجود', 'error')
        return redirect(url_for('index'))
    
    # Get active campaign for this product
    campaign = query_db('''
        SELECT c.*, 
               ROUND((1 - (? * 1.0 / ?)) * 100) as discount
        FROM campaigns c 
        WHERE c.product_id = ? AND c.status = "active"
        ORDER BY c.deadline ASC
        LIMIT 1
    ''', [product['deal_price'], product['original_price'], product_id], one=True)
    
    # Parse specs
    specs = json.loads(product['specs_json']) if product['specs_json'] else {}
    
    # Get related products
    related_products = query_db('''
        SELECT p.*, 
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM products p 
        WHERE p.category = ? AND p.id != ?
        ORDER BY RANDOM()
        LIMIT 4
    ''', [product['category'], product_id])
    
    return render_template('product_detail.html', 
                          product=product, 
                          campaign=campaign,
                          specs=specs,
                          related_products=related_products)

@app.route('/my-deals')
@login_required
def my_deals():
    """User dashboard - my deals."""
    user_id = session['user_id']
    
    # Get user's participated deals
    active_deals = query_db('''
        SELECT pa.*, c.target, c.current, c.deadline, c.status as campaign_status,
               p.name, p.image, p.deal_price,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM participants pa
        JOIN campaigns c ON pa.campaign_id = c.id
        JOIN products p ON c.product_id = p.id
        WHERE pa.user_id = ? AND pa.participant_status = "joined"
        ORDER BY pa.joined_at DESC
    ''', [user_id])
    
    processing_deals = query_db('''
        SELECT pa.*, c.target, c.current, c.deadline, c.status as campaign_status,
               p.name, p.image, p.deal_price,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM participants pa
        JOIN campaigns c ON pa.campaign_id = c.id
        JOIN products p ON c.product_id = p.id
        WHERE pa.user_id = ? AND pa.participant_status = "processing"
        ORDER BY pa.joined_at DESC
    ''', [user_id])
    
    completed_deals = query_db('''
        SELECT pa.*, c.target, c.current, c.deadline, c.status as campaign_status,
               p.name, p.image, p.deal_price,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM participants pa
        JOIN campaigns c ON pa.campaign_id = c.id
        JOIN products p ON c.product_id = p.id
        WHERE pa.user_id = ? AND pa.participant_status IN ("completed", "refunded")
        ORDER BY pa.joined_at DESC
    ''', [user_id])
    
    return render_template('my_deals.html',
                          active_deals=active_deals,
                          processing_deals=processing_deals,
                          completed_deals=completed_deals)

@app.route('/support')
def support():
    """Support center page."""
    # Get FAQs
    faqs = query_db('SELECT * FROM faqs ORDER BY category, id')
    
    # Group FAQs by category
    faq_categories = {}
    for faq in faqs:
        cat = faq['category']
        if cat not in faq_categories:
            faq_categories[cat] = []
        faq_categories[cat].append(faq)
    
    return render_template('support.html', faq_categories=faq_categories)

@app.route('/about')
def about():
    """About us page."""
    return render_template('about.html')

# ============================================================
# ROUTES - AUTH
# ============================================================

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page."""
    if 'user_id' in session:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        
        user = query_db('SELECT * FROM users WHERE email = ?', [email], one=True)
        
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['user_name'] = user['first_name']
            flash('مرحباً بعودتك!', 'success')
            
            next_url = request.args.get('next')
            if next_url:
                return redirect(next_url)
            return redirect(url_for('index'))
        else:
            flash('البريد الإلكتروني أو كلمة المرور غير صحيحة', 'error')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Register page."""
    if 'user_id' in session:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        errors = []
        
        # Validation
        if not first_name or len(first_name) < 2:
            errors.append('الاسم الأول يجب أن يكون حرفين على الأقل')
        
        if not last_name or len(last_name) < 2:
            errors.append('اسم العائلة يجب أن يكون حرفين على الأقل')
        
        if not email or '@' not in email:
            errors.append('البريد الإلكتروني غير صالح')
        
        # Libyan phone validation: must start with 09 and be exactly 10 digits
        if not phone or not phone.startswith('09') or len(phone) != 10 or not phone.isdigit():
            errors.append('رقم الهاتف يجب أن يبدأ بـ 09 ويتكون من 10 أرقام')
        
        if len(password) < 8:
            errors.append('كلمة المرور يجب أن تكون 8 أحرف على الأقل')
        
        if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            errors.append('كلمة المرور يجب أن تحتوي على أحرف وأرقام')
        
        if password != confirm_password:
            errors.append('كلمات المرور غير متطابقة')
        
        # Check existing email/phone
        existing_email = query_db('SELECT id FROM users WHERE email = ?', [email], one=True)
        if existing_email:
            errors.append('البريد الإلكتروني مستخدم بالفعل')
        
        existing_phone = query_db('SELECT id FROM users WHERE phone = ?', [phone], one=True)
        if existing_phone:
            errors.append('رقم الهاتف مستخدم بالفعل')
        
        if errors:
            for error in errors:
                flash(error, 'error')
            return render_template('register.html')
        
        # Create user
        password_hash = generate_password_hash(password)
        user_id = execute_db('''
            INSERT INTO users (first_name, last_name, email, phone, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', [first_name, last_name, email, phone, password_hash, datetime.now()])
        
        session['user_id'] = user_id
        session['user_name'] = first_name
        flash('تم إنشاء حسابك بنجاح!', 'success')
        return redirect(url_for('index'))
    
    return render_template('register.html')

@app.route('/logout')
def logout():
    """Logout."""
    session.clear()
    flash('تم تسجيل الخروج بنجاح', 'success')
    return redirect(url_for('index'))

# ============================================================
# ROUTES - API
# ============================================================

@app.route('/api/join-deal', methods=['POST'])
@login_required
def join_deal():
    """Join a deal."""
    data = request.get_json()
    campaign_id = data.get('campaign_id')
    
    if not campaign_id:
        return jsonify({'success': False, 'message': 'معرف الصفقة مطلوب'}), 400
    
    user_id = session['user_id']
    user = get_current_user()
    
    # Check if campaign exists and is active
    campaign = query_db('''
        SELECT c.*, p.name FROM campaigns c
        JOIN products p ON c.product_id = p.id
        WHERE c.id = ? AND c.status = "active"
    ''', [campaign_id], one=True)
    
    if not campaign:
        return jsonify({'success': False, 'message': 'الصفقة غير موجودة أو منتهية'}), 404
    
    # Check if already joined
    existing = query_db(
        'SELECT * FROM participants WHERE campaign_id = ? AND user_id = ?',
        [campaign_id, user_id], one=True
    )
    
    if existing:
        return jsonify({'success': False, 'message': 'أنت مشترك بالفعل في هذه الصفقة'}), 400
    
    # Check phone duplicate
    phone_exists = query_db(
        'SELECT * FROM participants WHERE campaign_id = ? AND user_phone = ?',
        [campaign_id, user['phone']], one=True
    )
    
    if phone_exists:
        return jsonify({'success': False, 'message': 'رقم الهاتف مسجل بالفعل في هذه الصفقة'}), 400
    
    # Join the deal
    try:
        execute_db('''
            INSERT INTO participants (campaign_id, user_id, user_phone, participant_status, joined_at)
            VALUES (?, ?, ?, "joined", ?)
        ''', [campaign_id, user_id, user['phone'], datetime.now()])
        
        # Update campaign current count
        execute_db('UPDATE campaigns SET current = current + 1 WHERE id = ?', [campaign_id])
        
        # Check if campaign reached target
        updated_campaign = query_db('SELECT * FROM campaigns WHERE id = ?', [campaign_id], one=True)
        if updated_campaign['current'] >= updated_campaign['target']:
            execute_db('UPDATE campaigns SET status = "success" WHERE id = ?', [campaign_id])
            execute_db('UPDATE participants SET participant_status = "processing" WHERE campaign_id = ?', [campaign_id])
        
        return jsonify({
            'success': True, 
            'message': 'تم التسجيل بنجاح!',
            'new_count': updated_campaign['current'],
            'target': updated_campaign['target'],
            'product_name': campaign['name']
        })
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'message': 'حدث خطأ، ربما أنت مشترك بالفعل'}), 400

@app.route('/api/submit-ticket', methods=['POST'])
def submit_ticket():
    """Submit support ticket."""
    data = request.get_json()
    
    subject = data.get('subject', '').strip()
    category = data.get('category', '').strip()
    message = data.get('message', '').strip()
    email = data.get('email', '').strip()
    
    if not all([subject, category, message]):
        return jsonify({'success': False, 'message': 'جميع الحقول مطلوبة'}), 400
    
    user_id = session.get('user_id')
    
    execute_db('''
        INSERT INTO support_tickets (user_id, subject, category, message, status, created_at)
        VALUES (?, ?, ?, ?, "open", ?)
    ''', [user_id, subject, category, message, datetime.now()])
    
    return jsonify({'success': True, 'message': 'تم إرسال طلبك بنجاح! سنتواصل معك قريباً'})

@app.route('/api/deals')
def get_deals():
    """Get deals with filters (for AJAX)."""
    category = request.args.get('category', '')
    sort = request.args.get('sort', 'newest')
    search = request.args.get('search', '')
    
    query = '''
        SELECT c.id, c.target, c.current, c.deadline, c.status,
               p.name, p.category, p.original_price, p.deal_price, 
               p.image, p.description, p.is_hot,
               ROUND((1 - (p.deal_price * 1.0 / p.original_price)) * 100) as discount
        FROM campaigns c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.status = "active"
    '''
    params = []
    
    if category:
        query += ' AND p.category = ?'
        params.append(category)
    
    if search:
        query += ' AND (p.name LIKE ? OR p.description LIKE ?)'
        params.extend([f'%{search}%', f'%{search}%'])
    
    if sort == 'ending_soon':
        query += ' ORDER BY c.deadline ASC'
    elif sort == 'highest_discount':
        query += ' ORDER BY discount DESC'
    elif sort == 'most_joined':
        query += ' ORDER BY c.current DESC'
    else:
        query += ' ORDER BY c.created_at DESC'
    
    deals = query_db(query, params)
    
    result = []
    for deal in deals:
        result.append({
            'id': deal['id'],
            'name': deal['name'],
            'category': deal['category'],
            'original_price': deal['original_price'],
            'deal_price': deal['deal_price'],
            'discount': deal['discount'],
            'image': deal['image'],
            'description': deal['description'],
            'is_hot': deal['is_hot'],
            'target': deal['target'],
            'current': deal['current'],
            'deadline': deal['deadline'],
            'status': deal['status']
        })
    
    return jsonify(result)

@app.route('/api/check-auth')
def check_auth():
    """Check if user is authenticated."""
    if 'user_id' in session:
        return jsonify({'authenticated': True, 'user_name': session.get('user_name')})
    return jsonify({'authenticated': False})

# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def not_found_error(error):
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_error(error):
    return render_template('500.html'), 500

# ============================================================
# RUN
# ============================================================

if __name__ == '__main__':
    app.run(debug=True, port=5000)
