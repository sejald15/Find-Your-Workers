# Find My Worker — System Architecture & Workflow

This document describes the **system architecture** and **entire workflow** of the Find My Worker service portal.

---

## 1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT (Browser)                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │   HTML/JS    │  │ Web Speech   │  │  Voice Widget │  │  Chatbot / Maps      │ │
│  │  (Templates) │  │ (STT)        │  │  (Mic Button)│  │  (Optional)          │ │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘ │
└─────────┼─────────────────┼─────────────────┼─────────────────────┼─────────────┘
          │                 │                 │                     │
          │ HTTP/HTTPS      │ (transcript)    │ POST /voice/command │ POST /chatbot
          │                 │                 │ POST /voice/speak   │ GET /api/nearby_workers
          ▼                 ▼                 ▼                     ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                         FLASK APPLICATION (app.py)                               │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  ROUTES:  /  /login  /register  /user_dashboard  /worker_dashboard       │   │
│  │           /browse_services  /book_service  /track_service  /subscription  │   │
│  │           /loyalty_rewards  /nearby_workers_page  /sos_alert  /chatbot   │   │
│  │           /admin_dashboard  /add_worker  /api/semantic_search  ...        │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │ voice_routes │  │ voice_       │  │ semantic_    │  │  Helpers (pricing,    │ │
│  │ /voice/*     │  │ assistant.py │  │ search.py    │  │  loyalty, distance)  │ │
│  │              │  │ (NLP + TTS)  │  │ (SentenceTransformer)                  │ │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘ │
└─────────┼─────────────────┼─────────────────┼─────────────────────┼─────────────┘
          │                 │                 │                     │
          ▼                 ▼                 ▼                     ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│  SQLite DB (service_portal.db)  │  semantic_index/  │  gTTS (optional, TTS)      │
│  users, workers, service_      │  embeddings.npy   │  (Google TTS API)          │
│  requests, reviews,            │  worker_meta.json │                            │
│  subscriptions, sos_alerts,    │                   │                            │
│  service_categories            │                   │                            │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Component Overview

| Component | Technology | Purpose |
|-----------|------------|---------|
| **Web Frontend** | HTML, Jinja2, Tailwind CSS, Font Awesome, JavaScript | Pages, forms, voice widget UI, chatbot UI |
| **Speech-to-Text (STT)** | Browser Web Speech API (webkitSpeechRecognition) | Converts user voice to text (client-side) |
| **Flask Backend** | Python 3, Flask | Routing, auth, business logic, APIs |
| **Voice Assistant** | voice_assistant.py | Keyword rules + TF-IDF/cosine NLP; intent → action |
| **Text-to-Speech (TTS)** | gTTS (Google TTS) | Converts response text to audio (server-side) |
| **Semantic Search** | sentence_transformers, numpy | Worker search by meaning (embeddings + cosine) |
| **Database** | SQLite (service_portal.db) | Users, workers, bookings, reviews, SOS, categories |
| **Semantic Index** | semantic_index/ (embeddings.npy, worker_meta.json) | Precomputed worker embeddings for search |

---

## 3. User Roles & Entry Points

```
                    ┌─────────────────┐
                    │   Landing (/)   │
                    └────────┬────────┘
                             │
         ┌───────────────────┼───────────────────┐
         │                   │                   │
         ▼                   ▼                   ▼
   ┌──────────┐       ┌──────────┐         ┌──────────┐
   │  Guest   │       │  Login   │         │ Register │
   │ (browse) │       │          │         │ (user /  │
   └────┬─────┘       └────┬─────┘         │  worker) │
        │                   │               └────┬─────┘
        │         ┌─────────┴─────────┐          │
        │         │                  │          │
        ▼         ▼                  ▼          ▼
   ┌─────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
   │  User   │  │   Worker    │  │    Admin    │  │  create_    │
   │(customer)│  │ (service   │  │ (dashboard, │  │  admin      │
   │         │  │  provider)  │  │  add worker,│  │  (one-time) │
   └─────────┘  └─────────────┘  │  seed, SOS) │  └─────────────┘
                                 └─────────────┘
```

- **User (customer)**: Book services, track requests, loyalty rewards, subscriptions, SOS, chatbot, nearby workers.
- **Worker**: Accept/decline/complete requests, update location, view earnings.
- **Admin**: Manage workers, view SOS alerts, build semantic index, seed data.

---

## 4. End-to-End Workflows

### 4.1 User: Find Worker & Book Service

```
User Dashboard
      │
      ├─► Browse by category ──► /browse_services/<category>
      │         │
      │         └─► (Optional) Semantic search ──► POST /api/semantic_search
      │                   │
      │                   └─► Returns workers ranked by meaning + rating + distance
      │
      ├─► Find nearby ──► /nearby_workers_page
      │         │
      │         └─► GET /api/nearby_workers?lat=&lon=&service_type=
      │                   │
      │                   └─► Haversine distance; returns workers within radius
      │
      └─► Select worker ──► /book_service/<worker_id>
                  │
                  ├─► POST form (service_type, date, time, location, ...)
                  │         │
                  │         └─► Dynamic pricing (peak/weekend) → INSERT service_requests
                  │                   └─► Award loyalty points
                  │
                  └─► Redirect to user_dashboard
```

### 4.2 User: Voice Command Flow

```
Voice Widget (on every page)
      │
      ├─► User clicks mic ──► Browser: Web Speech API (STT) ──► transcript
      │
      └─► POST /voice/command { "command": "<transcript>" }
                  │
                  ▼
            voice_assistant.process_command()
                  │
                  ├─► Rule-based: login, register, dashboard, nearby, chatbot, subscription,
                  │   loyalty, logout, SOS, exit, service keywords (plumber, electrician…)
                  │         │
                  │         └─► Return { type: "redirect"|"speak"|"speak_and_logout", url?, message }
                  │
                  └─► Else: NLP (TF-IDF + cosine similarity on intent & service examples)
                            └─► Return best-matching intent/service action
                  │
                  ▼
            Frontend: if (action.message) POST /voice/speak { text } → play base64 audio
                      if (action.type === "redirect") window.location.href = action.url
                      if (action.type === "speak_and_logout") redirect to /logout
```

### 4.3 Worker: Request & Location Flow

```
Worker Dashboard
      │
      ├─► Pending requests ──► manage_request/<id>/accept | decline | complete
      │         │
      │         └─► UPDATE service_requests (status, tracking_status); on complete → total_jobs++
      │
      └─► Location (for nearby) ──► POST /update_location { latitude, longitude }
                  │
                  └─► UPDATE workers (current_latitude, current_longitude, last_location_update)
```

### 4.4 Chatbot (Rule-Based)

```
Chatbot Widget ──► POST /chatbot { "message": "..." }
      │
      └─► get_chatbot_response() in app.py
                │
                └─► Keyword rules (hello, service, price, track, loyalty, premium, help…)
                    └─► Return { response, suggestions }
```

### 4.5 SOS Alert

```
SOS Alert Page ──► POST /sos_alert { latitude, longitude }
      │
      └─► INSERT sos_alerts (user_id, user_name, city, locality, worker_info, lat, lon)
      │
      └─► Admin: GET /api/sos_alerts → list of alerts (IST time)
```

### 4.6 Semantic Search (AI)

```
(Admin) Build index ──► POST /admin/build_semantic_index
      │
      └─► semantic_search.build_index()
                │
                └─► SentenceTransformer encodes worker profiles → embeddings.npy, worker_meta.json

(Any) Search ──► POST /api/semantic_search { query, top_k, category?, locality?, customer_lat?, customer_lon? }
      │
      └─► semantic_search.query() → worker_ids + scores
      │
      └─► get_workers_details(); re-rank by semantic + rating + distance (Haversine)
      │
      └─► Return { results: [ { ...worker, semantic_score, distance_km, score } ] }
```

---

## 5. Data Model (Core Tables)

| Table | Purpose |
|-------|---------|
| **users** | id, email, password, name, phone, address, city, locality, user_type (user/worker/admin), loyalty_points, is_premium |
| **workers** | user_id, skills, experience, hourly_rate, rating, total_jobs, availability, certifications, police_verified, vaccination_status, eco_friendly, current_latitude, current_longitude |
| **service_requests** | user_id, worker_id, service_type, description, location, locality, preferred_date/time, pricing fields, status, tracking_status |
| **reviews** | request_id, user_id, worker_id, rating, review |
| **subscriptions** | user_id, plan_type, start_date, end_date, status |
| **service_categories** | name, icon, seasonal_peak, eco_friendly_available, base_price |
| **sos_alerts** | user_id, user_name, city, locality, timestamp, worker_info (JSON), latitude, longitude |

---

## 6. API Summary

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | /voice/command | Voice intent → action (redirect/speak/logout) |
| POST | /voice/speak | Text → base64 audio (TTS) |
| POST | /api/semantic_search | Natural-language worker search |
| GET | /api/nearby_workers | Workers within radius of (lat, lon) |
| POST | /api/pricing_estimate | Dynamic pricing for service/date/time |
| POST | /chatbot | Chat message → response + suggestions |
| POST | /sos_alert | Raise SOS with location |
| GET | /api/sos_alerts | Admin: list SOS alerts |
| POST | /update_location | Worker: update GPS |
| POST | /admin/build_semantic_index | Admin: rebuild semantic index |

---

## 7. External / Optional Dependencies

| Dependency | Used for |
|------------|----------|
| **Web Speech API** | Browser microphone → text (STT) |
| **gTTS** | Server-side text → speech (TTS) |
| **SentenceTransformer (all-MiniLM-L6-v2)** | Semantic worker search embeddings |
| **scikit-learn (TF-IDF, cosine_similarity)** | Voice intent/service NLP fallback |
| **Faker** | Admin seed workers (test data) |

---

## 8. Security & Session

- **Session**: Flask session (server-side) stores `user_id`, `user_type`, `user_name`, `user_city`, `user_locality`, `loyalty_points`, `is_premium`.
- **Auth**: Passwords hashed with Werkzeug `generate_password_hash` / `check_password_hash`.
- **Protection**: `@login_required` on dashboard, booking, track, voice, chatbot, SOS; admin routes check `user_type == 'admin'`.

---

This is the **entire workflow and system architecture** for the Find My Worker project. You can use this document for presentations or reports (e.g. for your ma’am).
