import sqlite3
from flask import Flask, render_template, request, redirect, url_for, send_file, Response, jsonify
import uuid
import qrcode
import io
import csv
import zipfile
import smtplib
from email.message import EmailMessage
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont

app = Flask(__name__)
app.secret_key = 'super_secret_key'
DB_NAME = "tickets.db"

# --- GLOBAL SETTINGS ---
# Default Ticket Theme Color
TICKET_THEME = {"color": "#002147", "name": "Classic Blue"} 

def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tickets (
                id TEXT PRIMARY KEY,
                name TEXT,
                entry_type TEXT,
                email TEXT,
                phone TEXT,
                event_name TEXT,
                datetime TEXT,
                status TEXT,
                batch_id TEXT
            )
        ''')
        conn.commit()

init_db()

def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

# --- IMAGE GENERATION ---
def generate_qr_image(data):
    qr = qrcode.QRCode(box_size=10, border=1) # Reduced border for sleek look
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white")

# --- MODERN VERTICAL TICKET DESIGN (Navy/Gold + Texture) ---
def create_ticket_image(ticket_id, ticket_data):
    # 1. Canvas Configuration (Portrait)
    W, H = 450, 750
    corner_radius = 40
    split_y = int(H * 0.65) # Top 2/3 Navy, Bottom 1/3 Gold

    # 2. Color Palette
    navy = "#002147"
    gold = "#FFC107" # Vibrant Mustard
    white = "#FFFFFF"
    navy_text = "#001835"

    # 3. Fonts
    try:
        # Tech/Modern Fonts
        font_title = ImageFont.truetype("arialbd.ttf", 28)
        font_sub = ImageFont.truetype("arialbd.ttf", 20)
        font_label = ImageFont.truetype("arialbd.ttf", 13)
        font_val = ImageFont.truetype("arial.ttf", 18)
        font_footer = ImageFont.truetype("arial.ttf", 14)
    except:
        font_title = font_sub = font_label = font_val = font_footer = ImageFont.load_default()

    # 4. Setup Image (RGBA for transparency)
    base = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    mask = Image.new('L', (W, H), 0)
    draw_mask = ImageDraw.Draw(mask)
    draw_mask.rounded_rectangle((0, 0, W, H), radius=corner_radius, fill=255)

    img = Image.new('RGBA', (W, H))
    draw = ImageDraw.Draw(img)

    # --- TOP SECTION (Navy Blue + Texture) ---
    draw.rectangle([(0, 0), (W, split_y)], fill=navy)

    # Texture: Diagonal Lines (Low Opacity)
    texture = Image.new('RGBA', (W, split_y), (0, 0, 0, 0))
    d_tex = ImageDraw.Draw(texture)
    for i in range(-split_y, W, 25): # Draw lines every 25px
        d_tex.line([(i, 0), (i + split_y, split_y)], fill=(255, 255, 255, 15), width=2)
    
    img.alpha_composite(texture, (0, 0))
    draw = ImageDraw.Draw(img) # Re-init draw after composite

    # --- BOTTOM SECTION (Mustard Yellow) ---
    draw.rectangle([(0, split_y), (W, H)], fill=gold)

    # --- TOP CONTENT (Branding & Info) ---
    cx = W // 2 
    logo_y = 60

    # 1. LOGO INTEGRATION
    try:
        # Try to load static/event.png
        logo_path = "static/event.png"
        logo_img = Image.open(logo_path).convert("RGBA")
        
        # Resize logic to keep it within bounds
        logo_img.thumbnail((100, 100), Image.Resampling.LANCZOS)
        lw, lh = logo_img.size
        img.paste(logo_img, (cx - lw//2, logo_y - lh//2), logo_img)
    except:
        # Fallback Geometric Logo
        draw.ellipse((cx-35, logo_y-35, cx+35, logo_y+35), outline=gold, width=3)
        draw.ellipse((cx-25, logo_y-25, cx+25, logo_y+25), outline=white, width=1)
        draw.line((cx-50, logo_y, cx+50, logo_y), fill=gold, width=2)

    # 2. Titles
    draw.text((cx, logo_y + 60), "CHRIST COLLEGE PUNE", fill=gold, font=font_sub, anchor="mt")
    draw.text((cx, logo_y + 90), "GLORIA '25", fill=white, font=font_title, anchor="mt")

    # 3. Data Columns
    start_y = 250
    col1 = 40
    col2 = 240
    gap = 55

    def draw_field(x, y, label, val):
        draw.text((x, y), label.upper(), fill=gold, font=font_label)
        draw.text((x, y + 20), val, fill=white, font=font_val)

    # Row 1
    draw_field(col1, start_y, "TICKET ID", ticket_id)
    draw_field(col2, start_y, "ENTRY TYPE", ticket_data['entry_type'])

    # Row 2
    draw_field(col1, start_y + gap, "NAME", ticket_data['name'])
    draw_field(col2, start_y + gap, "DATE", "12 DEC 2025")

    # Row 3
    draw_field(col1, start_y + gap*2, "TIME SLOT", "05:00 PM - 09:00 PM")

    # --- SEPARATOR (Line & Notch) ---
    draw.line([(0, split_y), (W, split_y)], fill=navy, width=5)
    # Downward Notch
    notch_w = 30
    draw.polygon([
        (cx - notch_w, split_y), 
        (cx + notch_w, split_y), 
        (cx, split_y + 20)
    ], fill=navy)

    # --- BOTTOM CONTENT (Validation) ---
    # QR Code with White Border
    qr_size = 180
    qr_img = generate_qr_image(ticket_id).resize((qr_size, qr_size))
    
    qr_bg_size = qr_size + 20
    qr_bg = Image.new('RGB', (qr_bg_size, qr_bg_size), white)
    qr_bg.paste(qr_img, (10, 10))
    
    qr_y = split_y + 60
    img.paste(qr_bg, (cx - qr_bg_size//2, qr_y))

    # Footer URL
    draw.text((cx, H - 40), "christcollegepune.org/gloria25", fill=navy_text, font=font_footer, anchor="mm")

    # --- FINALIZE ---
    # Apply Rounded Corners
    final_img = Image.composite(img, base, mask)

    buffer = io.BytesIO()
    final_img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer

# --- EMAIL FUNCTION ---
def send_email_with_ticket(to_email, ticket_id, ticket_data):
    # ⚠️ APP PASSWORD REQUIRED
    SENDER_EMAIL = "your_email@gmail.com" 
    SENDER_PASSWORD = "xxxx xxxx xxxx xxxx" 

    try:
        msg = EmailMessage()
        msg['Subject'] = f"Invitation: Gloria '25 - {ticket_data['name']}"
        msg['From'] = SENDER_EMAIL
        msg['To'] = to_email
        msg.set_content(f"Dear {ticket_data['name']},\n\nWe are delighted to invite you to Gloria '25 at Christ College Pune.\nPlease find your official entry pass attached.\n\nTicket ID: {ticket_id}")

        # Attach Image
        img_buffer = create_ticket_image(ticket_id, ticket_data)
        msg.add_attachment(img_buffer.getvalue(), maintype='image', subtype='png', filename=f"Ticket_{ticket_id}.png")

        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
            smtp.login(SENDER_EMAIL, SENDER_PASSWORD)
            smtp.send_message(msg)
        return True
    except Exception as e:
        print(f"Email Error: {e}")
        return False

# --- ROUTES ---

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/add', methods=['GET', 'POST'])
def add_ticket():
    if request.method == 'POST':
        name = request.form['name']
        entry_type = request.form['entry_type']
        count = int(request.form['count'])
        email = request.form['email']
        phone = request.form['phone']
        
        # Unique Batch ID for this transaction
        batch_id = str(uuid.uuid4())[:8]
        generated_ids = []

        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.cursor()
            for i in range(count):
                ticket_id = str(uuid.uuid4())[:8].upper()
                generated_ids.append(ticket_id)
                cursor.execute('''
                    INSERT INTO tickets (id, name, entry_type, email, phone, event_name, datetime, status, batch_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (ticket_id, name, entry_type, email, phone, "Gloria '25", "12th Dec 2025", 'BOOKED', batch_id))
            conn.commit()
            
        # Reconstruct data for success page
        tickets_preview = {}
        for tid in generated_ids:
            tickets_preview[tid] = {'name': name, 'entry_type': entry_type, 'phone': phone, 'email': email}

        ids_str = ",".join(generated_ids)
        return render_template('success_multi.html', ids=generated_ids, ids_str=ids_str, db=tickets_preview, name=name)

    return render_template('add.html')

# --- ADMIN PANEL ---
@app.route('/admin')
def admin_panel():
    conn = get_db_connection()
    rows = conn.execute('SELECT * FROM tickets').fetchall()
    conn.close()
    
    # GROUP BY BATCH_ID
    groups = {}
    
    for row in rows:
        t = dict(row)
        b_id = t['batch_id'] if t['batch_id'] else "LEGACY_DATA"
        
        if b_id not in groups:
            groups[b_id] = {
                'name': t['name'], 
                'email': t['email'], 
                'phone': t['phone'], 
                'count': 0,
                'tickets': []
            }
        
        groups[b_id]['tickets'].append(t)
        groups[b_id]['count'] += 1
    
    # Sort: Newest batches first (reversed)
    sorted_groups = dict(reversed(list(groups.items())))
    
    return render_template('admin.html', groups=sorted_groups, current_theme=TICKET_THEME)

@app.route('/admin/set_theme/<color_name>')
def set_theme(color_name):
    global TICKET_THEME
    if color_name == 'blue':
        TICKET_THEME = {"color": "#002147", "name": "Classic Blue"}
    elif color_name == 'gold':
        TICKET_THEME = {"color": "#B8860B", "name": "Royal Gold"}
    elif color_name == 'red':
        TICKET_THEME = {"color": "#8B0000", "name": "Fiery Red"}
    return redirect(url_for('admin_panel'))

# --- COMMUNICATION ROUTES ---

@app.route('/send/whatsapp/<ticket_id>')
def send_whatsapp(ticket_id):
    conn = get_db_connection()
    ticket = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
    conn.close()
    
    if ticket:
        phone = ticket['phone']
        link = url_for('download_ticket', ticket_id=ticket_id, _external=True)
        text = f"Greetings {ticket['name']}. Your invitation for Gloria '25 is ready. Download: {link}"
        wa_url = f"https://wa.me/{phone}?text={text}"
        return redirect(wa_url)
    return "Ticket Not Found", 404

# API Email Route
@app.route('/api/send_email/<ticket_id>')
def api_send_email(ticket_id):
    conn = get_db_connection()
    ticket = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
    conn.close()
    
    if ticket:
        if not ticket['email']:
             return jsonify({'success': False, 'message': 'No email found'})

        success = send_email_with_ticket(ticket['email'], ticket_id, dict(ticket))
        if success:
            return jsonify({'success': True, 'message': 'Email Sent'})
        else:
            return jsonify({'success': False, 'message': 'SMTP Error'})
            
    return jsonify({'success': False, 'message': 'Ticket not found'})

# Backward compatibility
@app.route('/send/email/<ticket_id>')
def send_email_route(ticket_id):
    return api_send_email(ticket_id)

@app.route('/download_zip')
def download_zip():
    ids_str = request.args.get('ids')
    name_prefix = request.args.get('name', 'Tickets')
    
    if not ids_str: return "No IDs provided", 400
    ids = ids_str.split(',')
    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        with sqlite3.connect(DB_NAME) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            for index, tid in enumerate(ids):
                cursor.execute("SELECT * FROM tickets WHERE id = ?", (tid,))
                row = cursor.fetchone()
                if row:
                    ticket_data = dict(row)
                    img_data = create_ticket_image(tid, ticket_data)
                    fname = f"{ticket_data['name'].replace(' ', '_')}_{index+1}.png"
                    zf.writestr(fname, img_data.getvalue())

    zip_buffer.seek(0)
    zip_filename = f"{name_prefix.replace(' ', '_')}_Tickets.zip"
    return send_file(zip_buffer, mimetype='application/zip', as_attachment=True, download_name=zip_filename)

@app.route('/download/<ticket_id>')
def download_ticket(ticket_id):
    conn = get_db_connection()
    ticket = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
    conn.close()
    if not ticket: return "Not Found", 404
    img_buffer = create_ticket_image(ticket_id, dict(ticket))
    filename = f"{ticket['name'].replace(' ', '_')}_{ticket_id}.png"
    return send_file(img_buffer, mimetype='image/png', as_attachment=True, download_name=filename)

@app.route('/scan')
def scan_page(): return render_template('scan.html')

@app.route('/api/check/<ticket_id>')
def check_ticket_api(ticket_id):
    conn = get_db_connection()
    ticket = conn.execute('SELECT * FROM tickets WHERE id = ?', (ticket_id,)).fetchone()
    conn.close()
    if not ticket: return {'found': False}
    return {'found': True, 'ticket': dict(ticket)}

@app.route('/api/mark/<ticket_id>', methods=['POST'])
def mark_visited(ticket_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("UPDATE tickets SET status = 'VISITED' WHERE id = ?", (ticket_id,))
        conn.commit()
    return {'success': True}

@app.route('/qr_img/<ticket_id>')
def qr_img(ticket_id):
    img = generate_qr_image(ticket_id)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype='image/png')

if __name__ == '__main__':
    # '0.0.0.0' makes it accessible to other devices (like phones) on the network
    app.run(host='0.0.0.0', port=5000, debug=True)