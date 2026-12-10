# BidAssist AI — Step-by-Step Integration Guide

This module is built to plug directly into your existing **"AI-Powered Integrated Bid Compliance Verification Platform"** (Flask + MySQL + Bootstrap 5 + existing user authentication).

---

## Step 1: Copy the Module Files into Your Existing Project

Copy these folders/files into your existing Flask project root:

```text
your_existing_project/
├── config/
│   └── chatbot_config.py
├── database/
│   ├── chatbot_schema.sql
│   └── db_adapter.py
├── services/
│   ├── auth_adapter.py
│   ├── compliance_db_service.py
│   ├── document_retrieval.py
│   ├── embedding_service.py
│   ├── rag_service.py
│   └── chatbot_service.py
├── routes/
│   └── chatbot_routes.py
├── templates/
│   ├── chatbot.html
│   └── partials/chatbot_widget.html
└── static/
    ├── css/chatbot.css
    └── js/chatbot.js
```

> If your existing project already has `services/`, `routes/`, `templates/`, and `static/` folders, simply place the files inside those matching folders without overwriting your existing files.

---

## Step 2: Install Required Python Packages

Activate your virtual environment and run:

```bash
pip install -r requirements.txt
```

### Optional Tesseract OCR Setup (for scanned PDFs)
1. Install Tesseract OCR for Windows (e.g. `C:\Program Files\Tesseract-OCR\tesseract.exe`).
2. Add Kannada (`kan`) and English (`eng`) traineddata if scanning Kannada tenders.
3. Set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in your `.env` file.

---

## Step 3: Create the Chatbot MySQL Tables

Run [database/chatbot_schema.sql](database/chatbot_schema.sql) in your existing MySQL database:

```bash
mysql -u root -p bid_compliance_db < database/chatbot_schema.sql
```

This creates **only** the 4 missing chatbot tables (`IF NOT EXISTS`):
- `chatbot_conversations`
- `chatbot_messages`
- `document_embeddings`
- `chatbot_sources`

### Connecting to Your Existing Tables
If your existing tables use different names (for example `tender_docs` instead of `uploaded_documents`), update `.env`:

```env
TABLE_USERS=users
TABLE_BIDDERS=bidders
TABLE_TENDERS=tenders
TABLE_UPLOADED_DOCUMENTS=uploaded_documents
TABLE_TENDER_REQUIREMENTS=tender_requirements
TABLE_COMPLIANCE_RESULTS=compliance_results
TABLE_VERIFICATION_REPORTS=verification_reports
```

---

## Step 4: Configure Environment Variables & OpenAI API Key

Copy `.env.example` to `.env`:

```bash
copy .env.example .env
```

Set your OpenAI API key and MySQL credentials in `.env`:

```env
OPENAI_API_KEY=sk-your-real-openai-key
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_EMBEDDING_MODEL=text-embedding-3-small

BIDASSIST_DB_BACKEND=mysql
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_password
MYSQL_DATABASE=your_existing_database
```

> **Note:** Never place `OPENAI_API_KEY` inside HTML or JavaScript. All AI calls execute securely on the Flask backend.

---

## Step 5: Connect BidAssist AI to Your Existing Flask App

In your existing `app.py` (where `app = Flask(__name__)` is created):

```python
from dotenv import load_dotenv
from routes.chatbot_routes import init_chatbot_module

load_dotenv()

# Example: if you use Flask session["user_id"], BidAssist reads it automatically.
# Or pass a custom connection_factory / user_resolver if needed:
init_chatbot_module(app)
```

If your existing login stores user ID in a custom session key (e.g. `session["bidder_id"]`), set:
```env
BIDASSIST_SESSION_USER_KEY=bidder_id
```
Or pass a custom resolver:
```python
from flask_login import current_user

init_chatbot_module(
    app,
    user_resolver=lambda: current_user if current_user.is_authenticated else None,
)
```

### Add a Link or Floating Launcher to Your Existing Navigation
Inside your existing `base.html` navbar:
```html
<a class="nav-link" href="{{ url_for('chatbot.chatbot_page') }}">BidAssist AI</a>
```
Or include the floating launcher button at the bottom of your dashboard:
```jinja2
{% include 'partials/chatbot_widget.html' %}
```

---

## Step 6: Test Locally Right Away (Optional Demo Mode)

Before modifying your production app, you can preview the full BidAssist AI interface and backend using seeded demo data:

```bash
python app.py --demo
```

Then open `http://127.0.0.1:5000/login` in your browser. It logs in as a demo contractor and opens `/chatbot` with sample tender and compliance data.

---

## Step 7: API Endpoints Verification Checklist

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/chatbot` | `GET` | Render BidAssist AI interface |
| `/chatbot/ask` | `POST` | Ask tender/legal/compliance questions |
| `/chatbot/history` | `GET` | Fetch conversation messages & sources |
| `/chatbot/new` | `POST` | Create a new conversation |
| `/chatbot/clear` | `DELETE` | Clear one or all conversations |
| `/chatbot/upload` | `POST` | Upload & index PDF/DOCX into RAG |
| `/chatbot/suggestions` | `GET` | Fetch clickable suggested questions |
| `/chatbot/sources` | `GET` | List indexed documents & cited excerpts |
| `/chatbot/export` | `GET` | Download conversation history (`.txt` / `.json`) |
