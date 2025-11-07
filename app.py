# app.py
import os
import sqlite3
import secrets
import time
from datetime import datetime
from io import BytesIO
from functools import wraps

from flask import (
    Flask, request, redirect, url_for, send_file, render_template, flash,
    jsonify, session, abort
)
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

import qrcode

# import project config (expected in same folder)
from config import (
    BASE_DIR, UPLOAD_FOLDER, DB_PATH, DEBUG, TOKEN_EXPIRY,
    CAMERA_DEVICE_INDEX, PRINTER_NAME, ALLOWED_EXTENSIONS, MAX_FILE_SIZE, SIMULATE_PAYMENT
)

# ensure upload folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)

@app.context_processor
def inject_template_globals():
    # value in MB, integer
    max_mb = app.config.get('MAX_CONTENT_LENGTH', 0) // (1024 * 1024)
    return {
        "max_file_mb": max_mb,
        "registration_enabled": 'register' in app.view_functions
    }

# session secret - use env var in production
app.secret_key = os.environ.get("SMARTQR_SECRET") or secrets.token_hex(24)
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

# ---------------------
# Database helpers
# ---------------------
def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Create jobs and users tables if they do not exist. Add owner_username if missing."""
    conn = get_db_connection()
    cur = conn.cursor()
    # jobs table (base schema)
    cur.execute('''
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        token TEXT UNIQUE,
        filename TEXT,
        filepath TEXT,
        uploaded_at INTEGER,
        paid INTEGER DEFAULT 0,
        printed INTEGER DEFAULT 0,
        expires_at INTEGER
    )
    ''')
    # users table
    cur.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        is_admin INTEGER DEFAULT 0
    )
    ''')
    conn.commit()

    # Safe migration: add owner_username column if not present
    cur.execute("PRAGMA table_info(jobs)")
    existing_cols = [row[1] for row in cur.fetchall()]
    if 'owner_username' not in existing_cols:
        try:
            cur.execute("ALTER TABLE jobs ADD COLUMN owner_username TEXT")
            conn.commit()
            app.logger.info("DB migration: added owner_username column to jobs table")
        except Exception as e:
            app.logger.exception("Failed to add owner_username column: %s", e)

    conn.close()


# initialize DB at import/run time
init_db()

# ---------------------
# Utility functions
# ---------------------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def create_job_entry(filename, filepath, owner=None):
    token = secrets.token_urlsafe(16)
    uploaded_at = int(time.time())
    expires_at = uploaded_at + TOKEN_EXPIRY
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        'INSERT INTO jobs (token, filename, filepath, uploaded_at, expires_at, owner_username) VALUES (?,?,?,?,?,?)',
        (token, filename, filepath, uploaded_at, expires_at, owner)
    )
    conn.commit()
    conn.close()
    return token


def mark_paid(token):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('UPDATE jobs SET paid=1 WHERE token=?', (token,))
    conn.commit()
    conn.close()

def mark_printed_db(token):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('UPDATE jobs SET printed=1 WHERE token=?', (token,))
    conn.commit()
    conn.close()


def get_page_count(filepath):
    """Get the number of pages in a PDF file, or 1 for other files"""
    ext = filepath.rsplit('.', 1)[1].lower() if '.' in filepath else ''
    
    if ext == 'pdf':
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(filepath)
            page_count = len(reader.pages)
            return max(1, page_count)  # At least 1 page
        except Exception as e:
            app.logger.warning(f"Could not determine page count for {filepath}: {e}")
            return 1  # Default to 1 page instead of 0
    
    # For images and other files, return 1
    return 1


def calculate_price(num_pages, color_mode='bw', double_sided=False, copies=1, page_range='all'):
    """Calculate printing price based on settings"""
    # Ensure at least 1 page
    if num_pages <= 0:
        num_pages = 1
    
    # Parse page range
    actual_pages = num_pages
    if page_range != 'all':
        try:
            # Parse ranges like "1-5,8,10-12"
            pages = set()
            for part in page_range.split(','):
                if '-' in part:
                    start, end = map(int, part.split('-'))
                    pages.update(range(start, end + 1))
                else:
                    pages.add(int(part))
            actual_pages = len([p for p in pages if p <= num_pages])
        except:
            actual_pages = num_pages
    
    # Base price per page
    price_per_page = 5 if color_mode == 'color' else 2
    
    # Calculate base cost
    base_cost = actual_pages * price_per_page
    
    # Apply double-sided discount (20% off)
    if double_sided:
        base_cost = base_cost * 0.8
    
    # Multiply by copies
    total_cost = base_cost * copies
    
    return round(total_cost, 2)


# ---------------------
# Auth utilities
# ---------------------
# ---------------------
# Auth utilities
# ---------------------
def login_required(admin_only=False):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            username = session.get("user")
            if not username:
                # send admin-protected pages to admin login, others to user login
                if admin_only:
                    return redirect(url_for("admin_login", next=request.path))
                return redirect(url_for("user_login", next=request.path))

            # if admin_only, prefer session flag but fallback to DB check
            if admin_only:
                if session.get('is_admin') is None:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute("SELECT is_admin FROM users WHERE username=?", (username,))
                    row = cur.fetchone()
                    conn.close()
                    session['is_admin'] = bool(row[0]) if row else False

                if not session.get('is_admin'):
                    abort(403)

            return f(*args, **kwargs)
        return wrapped
    return decorator

# ---------------------
# Routes
# ---------------------
@app.route('/', methods=['GET', 'POST'])
def index():
    # POST: handle upload (add to cart)
    if request.method == 'POST':
        username = session.get('user')
        if not username:
            flash("Please log in to upload files.", "error")
            return redirect(url_for('user_login', next=request.path))

        # Check for 'files' field (supports multiple files)
        if 'files' not in request.files:
            flash("No file selected.", "error")
            return redirect(request.url)

        uploaded_files = request.files.getlist('files')
        if not uploaded_files or len(uploaded_files) == 0:
            flash("No file selected.", "error")
            return redirect(request.url)

        files_added = 0
        for uploaded_file in uploaded_files:
            if uploaded_file.filename == '':
                continue

            if not allowed_file(uploaded_file.filename):
                flash(f"Invalid file type for {uploaded_file.filename}. Skipped.", "warning")
                continue

            # prepare storage path with temp prefix
            filename = secure_filename(uploaded_file.filename)
            ts = int(time.time())
            temp_token = secrets.token_hex(8)
            stored_name = f"temp_{ts}_{temp_token}_{filename}"
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            path = os.path.join(UPLOAD_FOLDER, stored_name)

            try:
                uploaded_file.save(path)
                app.logger.info("Saved upload to %s by user %s", path, username)
            except Exception as e:
                app.logger.exception("Failed to save uploaded file")
                flash(f"Server error saving {filename}.", "error")
                continue

            # Get page count
            num_pages = get_page_count(path)
            
            # Get file size
            file_size = os.path.getsize(path)
            
            # Calculate initial price (default settings: B&W, single-sided, 1 copy, all pages)
            initial_price = calculate_price(num_pages, 'bw', False, 1, 'all')
            
            # Add to cart
            cart = session.get('cart', [])
            cart_item = {
                'temp_token': temp_token,
                'filename': filename,
                'filepath': path,
                'num_pages': num_pages,
                'file_size': file_size,
                'color_mode': 'bw',
                'double_sided': False,
                'copies': 1,
                'page_range': 'all',
                'amount': initial_price,
                'uploaded_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            cart.append(cart_item)
            session['cart'] = cart
            session.modified = True
            files_added += 1
        
        if files_added > 0:
            flash(f"Added {files_added} file(s) to cart!", "success")
            return redirect(url_for('cart'))
        else:
            flash("No valid files were uploaded.", "error")
            return redirect(request.url)

    # GET: render upload page and tell template if registration route exists
    registration_enabled = 'register' in app.view_functions
    
    # Get cart count for navigation
    cart = session.get('cart', [])
    cart_count = len(cart)
    
    return render_template('index.html', registration_enabled=registration_enabled, cart_count=cart_count)

# In your app.py

from datetime import datetime # Make sure this is imported at the top of your file

@app.route('/admin')
@login_required(admin_only=True)
def admin():
    conn = get_db_connection()
    cur = conn.cursor()
    # Step 1: Add 'owner_username' to the SELECT statement
    cur.execute(
        'SELECT id, token, filename, owner_username, uploaded_at, paid, printed, expires_at FROM jobs ORDER BY uploaded_at DESC'
    )
    rows = cur.fetchall()
    conn.close()
    
    formatted = []
    for r in rows:
        formatted.append({
            'id': r[0],
            'token': r[1],
            'filename': r[2],
            # Step 2: Add the owner's username to the dictionary
            'owner_username': r[3], 
            'uploaded_at': datetime.fromtimestamp(r[4]).strftime("%Y-%m-%d %H:%M:%S"),
            'paid': bool(r[5]),
            'printed': bool(r[6]),
            'expires_at': datetime.fromtimestamp(r[7]).strftime("%Y-%m-%d %H:%M:%S"),
        })
        
    return render_template('admin.html', jobs=formatted)

@app.route('/admin/add_user', methods=['GET', 'POST'])
@login_required(admin_only=True)
def admin_add_user():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        is_admin = 1 if request.form.get('is_admin') == 'on' else 0
        if not username or not password:
            flash("Username and password required", "error")
            return redirect(url_for('admin_add_user'))
        hashed = generate_password_hash(password)
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("INSERT INTO users (username, password, is_admin) VALUES (?, ?, ?)",
                        (username, hashed, is_admin))
            conn.commit()
            conn.close()
            flash("User created: " + username, "success")
            return redirect(url_for('admin'))
        except sqlite3.IntegrityError:
            flash("Username already exists", "error")
            return redirect(url_for('admin_add_user'))
        except Exception as e:
            flash("Error creating user: " + str(e), "error")
            return redirect(url_for('admin_add_user'))
    return render_template('add_user.html')

@app.route('/login', methods=['GET', 'POST'])
def user_login():
    """
    Regular user login page. Defaults to redirect to /myjobs after login.
    """
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        next_param = request.form.get('next') or request.args.get('next') or ''

        if not username or not password:
            flash("Missing username or password", "error")
            return redirect(url_for('user_login', next=next_param))

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT password, is_admin FROM users WHERE username=?", (username,))
        row = cur.fetchone()
        conn.close()

        if not row:
            flash("Invalid username or password", "error")
            return redirect(url_for('user_login', next=next_param))

        stored_hash, is_admin_flag = row[0], bool(row[1])

        if check_password_hash(stored_hash, password):
            session['user'] = username
            session['is_admin'] = is_admin_flag

            # Don't send regular users to /admin even if next_param was set
            if next_param and (not next_param.startswith('/admin') or is_admin_flag):
                return redirect(next_param)
            # default landing for regular login: myjobs (admins will land on admin)
            return redirect(url_for('admin' if is_admin_flag else 'myjobs'))
        else:
            flash("Invalid username or password", "error")
            return redirect(url_for('user_login', next=next_param))

    # GET
    return render_template('login.html')  # user login template


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    """
    Admin-only login page. Only accounts with is_admin == 1 may log in here.
    """
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        next_param = request.form.get('next') or request.args.get('next') or ''

        if not username or not password:
            flash("Missing username or password", "error")
            return redirect(url_for('admin_login', next=next_param))

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT password, is_admin FROM users WHERE username=?", (username,))
        row = cur.fetchone()
        conn.close()

        if not row:
            flash("Invalid username or password", "error")
            return redirect(url_for('admin_login', next=next_param))

        stored_hash, is_admin_flag = row[0], bool(row[1])

        if not is_admin_flag:
            flash("This account does not have admin access.", "error")
            return redirect(url_for('admin_login'))

        if check_password_hash(stored_hash, password):
            session['user'] = username
            session['is_admin'] = True
            # If next_param provided and it's inside /admin, redirect there, else default admin dashboard
            if next_param and next_param.startswith('/admin'):
                return redirect(next_param)
            return redirect(url_for('admin'))
        else:
            flash("Invalid username or password", "error")
            return redirect(url_for('admin_login', next=next_param))

    # GET
    return render_template('admin_login.html')  # separate admin template


@app.route('/logout')
def logout():
    session.pop('user', None)
    session.pop('is_admin', None)
    return redirect(url_for('index'))


# API endpoints for scanner/worker
@app.route('/file_by_token/<token>', methods=['GET'])
def file_by_token(token):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT filepath, paid, printed, expires_at FROM jobs WHERE token=?', (token,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "token_not_found"}), 404
    filepath, paid, printed, expires_at = row
    now = int(time.time())
    if now > expires_at:
        return jsonify({"error": "token_expired"}), 403
    if not paid:
        return jsonify({"error": "not_paid"}), 402
    if printed:
        return jsonify({"error": "already_printed"}), 409
    
    # Check if this is a batch job (multiple files separated by |||)
    if filepath and '|||' in filepath:
        filepaths = filepath.split('|||')
        return jsonify({"filepath": filepath, "filepaths": filepaths, "is_batch": True})
    else:
        return jsonify({"filepath": filepath, "is_batch": False})

@app.route('/mark_printed/<token>', methods=['POST'])
def mark_printed(token):
    try:
        mark_printed_db(token)
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/simulate_pay/<token>', methods=['POST'])
def simulate_pay(token):
    # use for testing payment webhooks or manual mark paid
    try:
        mark_paid(token)
        return jsonify({"status": "ok", "token": token})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# health check
@app.route('/health')
def health():
    return "ok"

# My jobs page for logged-in users
@app.route('/myjobs')
@login_required(admin_only=False)
def myjobs():
    username = session.get('user')
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        'SELECT * FROM jobs WHERE owner_username=? ORDER BY uploaded_at DESC',
        (username,)
    )
    rows = cur.fetchall()
    conn.close()
    formatted = []
    for r in rows:
        formatted.append(dict(r))
    
    # Get cart count for navigation
    cart = session.get('cart', [])
    cart_count = len(cart)
    
    return render_template('myjobs.html', jobs=formatted, cart_count=cart_count)
@app.route('/regenerate_qr/<token>')
@login_required()
def regenerate_qr(token):
    """Display QR code in a popup window with job details"""
    username = session.get('user')
    conn = get_db_connection()

    # Check that the job exists and belongs to this user
    job = conn.execute(
        'SELECT * FROM jobs WHERE token = ?', (token,)
    ).fetchone()
    conn.close()

    if not job or job['owner_username'] != username:
        abort(404)

    if job['printed']:
        flash("This job has already been printed.", "error")
        return redirect(url_for('myjobs'))

    # Render the QR popup template with job details
    return render_template('qr_popup.html', job=job)


@app.route('/regenerate_qr_image/<token>')
@login_required()
def regenerate_qr_image(token):
    """Generate and return QR code image"""
    username = session.get('user')
    conn = get_db_connection()

    # Check that the job exists and belongs to this user
    job = conn.execute(
        'SELECT owner_username, printed FROM jobs WHERE token = ?', (token,)
    ).fetchone()
    conn.close()

    if not job or job['owner_username'] != username:
        abort(404)

    if job['printed']:
        flash("This job has already been printed.", "error")
        return redirect(url_for('myjobs'))

    # Generate QR code
    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(token)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buf = BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)

    return send_file(buf, mimetype='image/png')


# ============ CART SYSTEM ROUTES ============

@app.route('/cart')
@login_required(admin_only=False)
def cart():
    """Display shopping cart"""
    username = session.get('user')
    cart_items = session.get('cart', [])
    
    total_docs = len(cart_items)
    total_pages = sum(item['num_pages'] for item in cart_items)
    total_amount = sum(item['amount'] for item in cart_items)
    
    return render_template('cart.html', 
                         cart=cart_items,
                         total_docs=total_docs,
                         total_pages=total_pages,
                         total_amount=total_amount,
                         cart_count=total_docs)


@app.route('/update_cart_item/<temp_token>', methods=['POST'])
@login_required(admin_only=False)
def update_cart_item(temp_token):
    """Update cart item settings"""
    cart = session.get('cart', [])
    
    # Find the item in cart
    item_index = None
    for i, item in enumerate(cart):
        if item['temp_token'] == temp_token:
            item_index = i
            break
    
    if item_index is None:
        flash('Item not found in cart', 'error')
        return redirect(url_for('cart'))
    
    # Get updated settings from form
    color_mode = request.form.get('color_mode', 'bw')
    copies = int(request.form.get('copies', 1))
    page_range = request.form.get('page_range', 'all')
    double_sided = 'double_sided' in request.form
    
    # Recalculate price
    num_pages = cart[item_index]['num_pages']
    new_amount = calculate_price(num_pages, color_mode, double_sided, copies, page_range)
    
    # Update cart item
    cart[item_index]['color_mode'] = color_mode
    cart[item_index]['copies'] = copies
    cart[item_index]['page_range'] = page_range
    cart[item_index]['double_sided'] = double_sided
    cart[item_index]['amount'] = new_amount
    
    session['cart'] = cart
    session.modified = True
    
    flash('Cart item updated successfully', 'success')
    return redirect(url_for('cart'))


@app.route('/remove_from_cart/<temp_token>', methods=['POST'])
@login_required(admin_only=False)
def remove_from_cart(temp_token):
    """Remove item from cart"""
    cart = session.get('cart', [])
    
    # Find and remove the item
    cart = [item for item in cart if item['temp_token'] != temp_token]
    
    # Delete the temp file
    for file in os.listdir(UPLOAD_FOLDER):
        if temp_token in file:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, file))
            except:
                pass
    
    session['cart'] = cart
    session.modified = True
    
    flash('Item removed from cart', 'success')
    return redirect(url_for('cart'))


@app.route('/clear_cart', methods=['POST'])
@login_required(admin_only=False)
def clear_cart():
    """Clear entire cart"""
    cart = session.get('cart', [])
    
    # Delete all temp files
    for item in cart:
        try:
            os.remove(item['filepath'])
        except:
            pass
    
    session['cart'] = []
    session.modified = True
    
    flash('Cart cleared', 'success')
    return redirect(url_for('cart'))


@app.route('/preview_cart_item/<temp_token>')
@login_required(admin_only=False)
def preview_cart_item(temp_token):
    """Preview a cart item (PDF or image) - shows ALL pages for PDFs"""
    cart = session.get('cart', [])
    
    # Find the item in cart
    item = None
    for cart_item in cart:
        if cart_item['temp_token'] == temp_token:
            item = cart_item
            break
    
    if not item:
        abort(404)
    
    filepath = item['filepath']
    if not os.path.exists(filepath):
        abort(404)
    
    # Get file extension
    ext = item['filename'].rsplit('.', 1)[1].lower() if '.' in item['filename'] else ''
    
    # For PDF files, render the template that shows all pages
    if ext == 'pdf':
        return render_template('preview_cart_item.html', item=item, ext=ext)
    
    # For images, also use the template for consistent UI
    elif ext in ['jpg', 'jpeg', 'png', 'gif', 'bmp']:
        return render_template('preview_cart_item.html', item=item, ext=ext)
    
    # For other files, just send them directly
    else:
        return send_file(filepath)


@app.route('/serve_cart_file/<temp_token>')
@login_required(admin_only=False)
def serve_cart_file(temp_token):
    """Serve the actual file content for preview iframes"""
    cart = session.get('cart', [])
    
    # Find the item in cart
    item = None
    for cart_item in cart:
        if cart_item['temp_token'] == temp_token:
            item = cart_item
            break
    
    if not item:
        abort(404)
    
    filepath = item['filepath']
    if not os.path.exists(filepath):
        abort(404)
    
    # Get file extension
    ext = item['filename'].rsplit('.', 1)[1].lower() if '.' in item['filename'] else ''
    
    # Serve PDF files
    if ext == 'pdf':
        return send_file(filepath, mimetype='application/pdf')
    
    # Serve image files
    elif ext in ['jpg', 'jpeg']:
        return send_file(filepath, mimetype='image/jpeg')
    elif ext == 'png':
        return send_file(filepath, mimetype='image/png')
    elif ext == 'gif':
        return send_file(filepath, mimetype='image/gif')
    
    # Serve other files
    else:
        return send_file(filepath)


@app.route('/checkout', methods=['POST'])
@login_required(admin_only=False)
def checkout():
    """Process cart checkout - creates batch job with single payment"""
    username = session.get('user')
    cart = session.get('cart', [])
    
    if not cart:
        flash('Cart is empty', 'error')
        return redirect(url_for('cart'))
    
    # Generate single batch token for all files
    batch_token = secrets.token_hex(8)
    
    # Calculate totals
    total_pages = sum(item['num_pages'] for item in cart)
    total_amount = sum(item['amount'] for item in cart)
    
    # Store batch details in session for payment page
    session['batch_details'] = {
        'token': batch_token,
        'files': cart.copy(),
        'total_pages': total_pages,
        'total_amount': total_amount
    }
    
    # Rename all temp files to use batch token
    for item in cart:
        old_path = item['filepath']
        filename = item['filename']
        new_filename = f"{batch_token}_{filename}"
        new_path = os.path.join(UPLOAD_FOLDER, new_filename)
        
        try:
            os.rename(old_path, new_path)
            item['filepath'] = new_path
            item['batch_token'] = batch_token
        except Exception as e:
            app.logger.error(f"Error renaming file: {e}")
    
    # Clear the cart
    session['cart'] = []
    session.modified = True
    
    # Redirect to payment page
    return redirect(url_for('payment', token=batch_token))


@app.route('/payment/<token>', methods=['GET', 'POST'])
@login_required(admin_only=False)
def payment(token):
    """Payment page for single job or batch"""
    username = session.get('user')
    
    # Check if this is a batch payment from session
    batch_details = session.get('batch_details')
    if batch_details and batch_details.get('token') == token:
        # This is a batch checkout
        if request.method == 'POST':
            # Process batch payment
            payment_method = request.form.get('payment_method', 'cash')
            
            conn = get_db_connection()
            cur = conn.cursor()
            
            # Create a single database entry for the batch
            now = int(time.time())
            expires = now + (7 * 24 * 3600)  # 7 days
            
            # Combine all filenames and filepaths
            all_filenames = ' | '.join([f['filename'] for f in batch_details['files']])
            all_filepaths = '|||'.join([f['filepath'] for f in batch_details['files']])  # Use ||| separator
            
            cur.execute('''INSERT INTO jobs 
                (token, filename, filepath, owner_username, uploaded_at, paid, printed, 
                 num_pages, color_mode, double_sided, copies, page_range, amount, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (token, all_filenames, all_filepaths, username, now, 1, 0,
                 batch_details['total_pages'], 'mixed', 0, 1, 'all', 
                 batch_details['total_amount'], expires))
            
            conn.commit()
            conn.close()
            
            # Generate QR code
            qr_path = os.path.join('qrcodes', f"{token}.png")
            qr = qrcode.QRCode(box_size=6, border=2)
            qr.add_data(token)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            img.save(qr_path)
            
            # Clear batch details from session
            session.pop('batch_details', None)
            session.modified = True
            
            flash(f'Payment successful! Your batch order token: {token}', 'success')
            return redirect(url_for('myjobs'))
        
        # GET request - show payment page
        job = {
            'token': token,
            'filename': f"Batch Order ({len(batch_details['files'])} files)",
            'num_pages': batch_details['total_pages'],
            'amount': batch_details['total_amount'],
            'uploaded_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            'color_mode': 'mixed',
            'double_sided': False,
            'copies': 1,
            'page_range': 'all'
        }
        return render_template('payment.html', job=job)
    
    # Not a batch - check for existing job in database
    conn = get_db_connection()
    job = conn.execute('SELECT * FROM jobs WHERE token = ?', (token,)).fetchone()
    conn.close()
    
    if not job or job['owner_username'] != username:
        abort(404)
    
    if job['paid']:
        flash('This job has already been paid for.', 'info')
        return redirect(url_for('myjobs'))
    
    if request.method == 'POST':
        # Process payment
        payment_method = request.form.get('payment_method', 'cash')
        
        conn = get_db_connection()
        conn.execute('UPDATE jobs SET paid = 1 WHERE token = ?', (token,))
        conn.commit()
        conn.close()
        
        flash(f'Payment successful! Token: {token}', 'success')
        return redirect(url_for('myjobs'))
    
    return render_template('payment.html', job=job)


@app.route('/preview/<token>')
@login_required(admin_only=False)
def preview(token):
    """Preview a job file"""
    username = session.get('user')
    conn = get_db_connection()
    job = conn.execute('SELECT * FROM jobs WHERE token = ?', (token,)).fetchone()
    conn.close()
    
    if not job or job['owner_username'] != username:
        abort(404)
    
    # Find the file
    filename = job['filename']
    filepath = os.path.join(UPLOAD_FOLDER, f"{token}_{filename}")
    
    # If batch job, try to find first file
    if ' | ' in filename:
        first_file = filename.split(' | ')[0]
        filepath = os.path.join(UPLOAD_FOLDER, f"{token}_{first_file}")
    
    if not os.path.exists(filepath):
        # Try without token prefix
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        if not os.path.exists(filepath):
            abort(404)
    
    return send_file(filepath)


@app.route('/download/<token>')
@login_required(admin_only=False)
def download(token):
    """Download a job file"""
    username = session.get('user')
    conn = get_db_connection()
    job = conn.execute('SELECT * FROM jobs WHERE token = ?', (token,)).fetchone()
    conn.close()
    
    if not job or job['owner_username'] != username:
        abort(404)
    
    # Find the file
    filename = job['filename']
    filepath = os.path.join(UPLOAD_FOLDER, f"{token}_{filename}")
    
    if not os.path.exists(filepath):
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        if not os.path.exists(filepath):
            abort(404)
    
    return send_file(filepath, as_attachment=True, download_name=filename)


@app.route('/delete_job/<token>', methods=['POST'])
@login_required(admin_only=False)
def delete_job(token):
    """Delete a job"""
    username = session.get('user')
    conn = get_db_connection()
    job = conn.execute('SELECT * FROM jobs WHERE token = ?', (token,)).fetchone()
    
    if not job or job['owner_username'] != username:
        conn.close()
        abort(404)
    
    if job['printed']:
        conn.close()
        flash('Cannot delete a job that has been printed.', 'error')
        return redirect(url_for('myjobs'))
    
    # Delete from database
    conn.execute('DELETE FROM jobs WHERE token = ?', (token,))
    conn.commit()
    conn.close()
    
    # Delete files
    filename = job['filename']
    filepath = os.path.join(UPLOAD_FOLDER, f"{token}_{filename}")
    if os.path.exists(filepath):
        os.remove(filepath)
    
    # Delete QR code
    qr_path = os.path.join('qrcodes', f"{token}.png")
    if os.path.exists(qr_path):
        os.remove(qr_path)
    
    flash('Job deleted successfully', 'success')
    return redirect(url_for('myjobs'))


# Registration route for new users

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        if not username or not password:
            flash("Username and password required", "error")
            return redirect(url_for('register'))
        hashed = generate_password_hash(password)
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("INSERT INTO users (username, password, is_admin) VALUES (?, ?, ?)",
                        (username, hashed, 0))
            conn.commit()
            conn.close()
            flash("Account created. Please log in.", "success")
            return redirect(url_for('user_login'))

        except sqlite3.IntegrityError:
            flash("Username already exists", "error")
            return redirect(url_for('register'))
    return render_template('register.html')


# ---------------------
# Run app
# ---------------------
if __name__ == '__main__':
    # ensure upload dir exists (already made above but double-check)
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    init_db()
    # run without reloader to avoid double-process DB confusion
    app.run(host='0.0.0.0', port=5000, debug=DEBUG, use_reloader=False)
