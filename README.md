
# Smart Bookstore System (SBS)

An AI-powered bookstore application developed for **CSC 322 — Software Engineering** at the City College of New York.

The Smart Bookstore System combines catalog management, simulated book purchasing, biometric authentication, AI-powered assistance, personalized recommendations, and automated customer membership management.

The application is designed to operate locally using **Python Flask, JSON storage, and Ollama**, without requiring a cloud database, real payment processing, or paid AI APIs.

## 1. Project Objectives

- Develop an interactive bookstore web interface.
- Support visitors, registered customers, VIP customers, and administrators.
- Implement face and voice biometric authentication.
- Allow customers to search, browse, and purchase books.
- Integrate a local AI assistant using Retrieval-Augmented Generation (RAG).
- Provide personalized book recommendations.
- Automate VIP promotions and discounts.
- Support customer reviews and content moderation.
- Maintain inventory, account records, and administrative audit history.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, Flask |
| Local Storage | JSON files |
| AI Assistant | Ollama, local LLM |
| AI Retrieval | Local catalog, policies, account records |
| Authentication | Replaceable face/voice biometric adapters |
| Architecture | Controller-Service-Repository |
| Testing | Pytest |
| Version Control | Git and GitHub |

## 3. System Architecture

```mermaid
flowchart TD
    U["Users: VS / RC / VC / SU"]
    GUI["Browser GUI"]
    CTRL["Flask Controllers"]

    U --> GUI
    GUI --> CTRL

    CTRL --> AUTH["Authentication"]
    CTRL --> CAT["Catalog"]
    CTRL --> BUY["Purchase"]
    CTRL --> AI["AI Assistant"]
    CTRL --> REV["Reviews"]
    CTRL --> ADM["Admin"]
    CTRL --> VOICE["Voice Mode"]

    AUTH --> BIO["Biometric Adapter"]
    CAT --> REPO["JSON Repository"]
    BUY --> POLICY["Business Policies"]
    BUY --> REPO
    AI --> OLLAMA["Local Ollama LLM"]
    AI --> REPO
    REV --> POLICY
    REV --> REPO
    ADM --> REPO
    VOICE --> CTRL

    AUTH --> REPO
    POLICY --> REPO
```

### Architectural Components

**Frontend:** Provides catalog browsing, login, checkout, chatbot, reviews, and staff interfaces.

**Controllers:** Receive requests, check authorization, validate input, and invoke application services.

**Services:** Implement authentication, searching, purchasing, recommendations, moderation, and business rules.

**Repository:** Stores application data in local JSON snapshots with locking and atomic file replacement.

**AI Assistant:** Uses Ollama to generate responses grounded in authorized local bookstore records.

**Biometric Adapters:** Provide replaceable interfaces for face and voice recognition models.

## 4. User Roles

| Role | Permissions |
|---|---|
| Visitor (VS) | Browse, search, general AI assistance |
| Registered Customer (RC) | Purchase, reviews, balance, personalized recommendations |
| VIP Customer (VC) | All RC privileges and 10% discount |
| Super-User (SU) | Inventory management, moderation, customer deposits, account reinstatement, staff account creation |

VIP customers are automatically promoted after more than three completed purchases or more than $200 in lifetime spending.

## 5. Core Features

### Biometric Authentication
- Visitors create an account at `/register` by capturing one face photo or voice clip with the camera or microphone. They then sign in with that method.
- A face or voice that is already registered cannot register again.
- Sign-in compares the live sample with the enrolled ones and rejects low-confidence matches. Live samples are never saved.
- Accounts that are suspended or have a negative balance cannot sign in.
- Demo login (`DEMO_MODE=1`, localhost only) is limited to the three seed accounts.

### Book Catalog
- Search by title, author, category, publication date, or cover image.
- Display book details, ratings, prices, and availability.
- Use locally maintained catalog records.

### Purchasing System
- Simulated account balance. New customers start at $0.00 and add funds on their account page, or store staff add funds for them.
- Inventory and order-history updates.
- A $1 fine when a purchase exceeds the available balance. The cart warns about the fine before checkout.
- Automatic suspension when the balance becomes negative.

### VIP Membership
- Automatic promotion based on purchase count or spending.
- A 10% discount on subsequent VIP purchases.

### AI Chat Assistant
- Local Ollama language model.
- Retrieval-Augmented Generation using bookstore records.
- Personalized responses for authenticated customers.
- Source disclosure for store-specific versus general answers.
- Authorization checks to protect customer information.

### Book Recommendations
- Top-three recommendations.
- Popularity-based suggestions for visitors.
- Personalized genre and author matching for customers.

### Ratings and Moderation
- One-to-five-star ratings.
- Higher weight for verified purchases.
- Taboo-word detection and censoring.
- Automatic comment blocking above three taboo words.
- Warning, suspension, and VIP demotion policies.

### Administrative Dashboard
- Add and edit books.
- Manage prohibited words.
- Add funds to customer accounts.
- Reinstate suspended accounts, removing 1 or 2 warnings and recording any deposit needed.
- Create staff accounts enrolled with the new staff member's face or voice.
- Maintain staff audit records.

### Voice Accessibility (Proposed)
- Voice-controlled searching.
- Spoken results.
- Explicit voice confirmation for purchases.
- Visual GUI fallback.

This feature remains subject to team approval.

## 6. Data Design

The application models the following entities:

- Account
- Session
- Biometric
- Book
- Order
- OrderLine
- Review
- Audit
- TabooWord
- PolicyDocument

Monetary amounts are stored as integer cents. Purchase history preserves historical prices.

Repository updates use a locked transaction and atomic JSON snapshot replacement to prevent partial updates.

## 7. Security and Reliability

- Server-side role-based authorization.
- Private records accessible only to authorized users.
- Enrollment samples kept as local files in `data/biometrics/`, outside version control; sign-in samples discarded after matching.
- Failed biometric authentication denies access.
- Purchase transactions preserve data consistency.
- Administrative changes are audited.
- Local LLM failures return explicit errors.
- No real customer data or secrets are required for development.

## 8. Local Development

Prerequisites:

- Python 3
- Git
- Ollama for AI functionality
- A supported local biometric model for biometric login

Planned development commands:

```bash
git clone <repository-url>
cd smart-bookstore-system

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

The commands above describe the intended setup after the implementation files are created. On Windows without WSL, virtual environment activation differs.

### Face and voice sign-in

Biometric sign-in needs extra packages and the `ffmpeg` audio converter. On macOS with Homebrew:

```bash
brew install ffmpeg cmake libpng
CMAKE_PREFIX_PATH=/opt/homebrew pip install -r requirements-biometric.txt
```

Building `dlib` can take several minutes. `CMAKE_PREFIX_PATH` makes it use Homebrew's `libpng`. Use Chrome at `http://localhost:5000`, because browsers allow the camera and microphone only on secure pages, and `localhost` counts as one.

To sign in as a seed account without a face or voice sample, start the app with `DEMO_MODE=1 python run.py`. Demo sign-in works only from the same computer, and only for the seed accounts: Alex Customer, Taylor VIP and Jordan Staff. Jordan Staff can then create real staff accounts from the Staff Dashboard.

## 9. Testing

Testing will cover:

- Authentication and permissions.
- Catalog search and invalid filters.
- Purchase calculations and overspending.
- VIP promotion and discounts.
- Weighted ratings and moderation.
- JSON transaction consistency.
- AI assistant authorization.
- Administrative access controls.

Run the planned automated tests with:

```bash
pytest
```

## 10. Documentation

- [`docs/reports/`](docs/reports/) — Phase I Software Requirements Specification and Phase II Design Report.
- [`docs/reports/uc1-report-update.md`](docs/reports/uc1-report-update.md) — How UC-1 biometric login, enrollment, deposits and reinstatement were finally built, as an update to both reports.
- [`docs/biometric-matching.md`](docs/biometric-matching.md) — Why sign-in matches embeddings instead of training a classifier.
- `docs/architecture/` — Architecture and design diagrams.

These documents define the expected behavior and proposed system design.

## 11. Project Team

**CSC 322 — Software Engineering**

**City College of New York**

**Team Y**

| Name | Role |
|---|---|
| Sufyaan Mohammed | |
| Muhaymen Dali | |
| Syed Karim | |
| Sazedur Khan | |
| Waliur Rahman Sun | |

## 12. Project Status

Design and implementation planning stage.

The SRS and Phase II Design Report define the system requirements and proposed architecture. Full backend implementation, integration, and testing remain to be completed.


## Additional demo features (manual-merge patch)

- Staff dashboard → Blocked words: view the 100 most recent blocked reviews, staff-only censored preview, match count, customer, and book. Existing older blocked entries do not contain text.
- Expand the catalog once with `python scripts/expand_catalog.py` (adds 30 curated public-domain titles, safely rerunnable). These are fictional demo prices and stocks; custom photo covers are optional.
- RC and VIP customers receive different membership answers from the AI assistant without exposing other customers' records.
- Optional local voice mode: `pip install -r requirements-speech.txt`, `sudo apt install espeak-ng`, `export LOCAL_SPEECH=1`, then restart Flask. Transcription uses faster-whisper; the model may download on first use, after which it runs locally. Voice mode continues to work through typed commands without the optional dependencies.
- Face login design rationale for your presentation: `docs/why-not-yolo-demo.md` and `docs/biometric-matching.md`.

Run focused tests with `pytest -q tests/test_pending_fixes.py`.
