import os
import json
import sqlite3
import numpy as np
from sentence_transformers import SentenceTransformer

INDEX_DIR = os.path.join(os.path.dirname(__file__), 'semantic_index')
EMB_PATH = os.path.join(INDEX_DIR, 'embeddings.npy')
META_PATH = os.path.join(INDEX_DIR, 'worker_meta.json')
MODEL_NAME = os.getenv('SENTENCE_MODEL', 'all-MiniLM-L6-v2')

_model = None
_embeddings = None
_worker_meta = None


def _ensure_index_dir():
    if not os.path.exists(INDEX_DIR):
        os.makedirs(INDEX_DIR, exist_ok=True)


def _load_model():
    global _model
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    return _model


def build_index(db_path='service_portal.db'):
    """Builds embeddings for available workers and saves them to disk."""
    _ensure_index_dir()
    model = _load_model()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute('''
        SELECT w.id, u.name, u.locality, u.city, w.skills, w.description,
               w.certifications, w.rating, w.experience
        FROM workers w
        JOIN users u ON w.user_id = u.id
        WHERE w.availability = 'available'
    ''').fetchall()
    conn.close()

    texts = []
    meta = []
    for r in rows:
        text = (f"{r['name']}. Skills: {r['skills']}. Description: {r['description'] or ''}. "
                f"Certifications: {r['certifications'] or ''}. Locality: {r['locality']}, {r['city']}. "
                f"Rating: {r['rating'] or 0}. Experience: {r['experience'] or 0} years.")
        texts.append(text)
        meta.append({
            'id': r['id'],
            'name': r['name'],
            'skills': r['skills'],
            'locality': r['locality'],
            'city': r['city']
        })

    if not texts:
        # Save empty files
        np.save(EMB_PATH, np.zeros((0, 384)))
        with open(META_PATH, 'w', encoding='utf-8') as f:
            json.dump(meta, f)
        return {'count': 0}

    embeddings = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
    np.save(EMB_PATH, embeddings)
    with open(META_PATH, 'w', encoding='utf-8') as f:
        json.dump(meta, f)

    return {'count': len(meta)}


def _load_index():
    global _embeddings, _worker_meta
    if _embeddings is None:
        if not os.path.exists(EMB_PATH) or not os.path.exists(META_PATH):
            return False
        _embeddings = np.load(EMB_PATH)
        with open(META_PATH, 'r', encoding='utf-8') as f:
            _worker_meta = json.load(f)
    return True


def _cosine_sim(a, b):
    a_norm = a / np.linalg.norm(a, axis=1, keepdims=True)
    b_norm = b / np.linalg.norm(b)
    return a_norm @ b_norm


def query(query_text, top_k=5, category=None, locality=None):
    """Returns list of worker meta dicts with similarity scores."""
    if not _load_index():
        # No index built yet
        return []

    model = _load_model()
    q_emb = model.encode([query_text], convert_to_numpy=True)[0]

    sims = _cosine_sim(_embeddings, q_emb)
    idxs = np.argsort(-sims)[: top_k * 5]  # take more then filter

    results = []
    for i in idxs:
        m = _worker_meta[i]
        score = float(sims[i])
        # Apply simple filters if provided
        if category and category.lower() not in (m.get('skills') or '').lower():
            continue
        if locality and locality.lower() not in (m.get('locality') or '').lower():
            continue
        results.append({'worker_id': m['id'], 'name': m.get('name'), 'skills': m.get('skills'), 'locality': m.get('locality'), 'score': score})
        if len(results) >= top_k:
            break
    return results


def get_workers_details(worker_ids, db_path='service_portal.db'):
    if not worker_ids:
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    placeholder = ','.join('?' for _ in worker_ids)
    query = f'''
        SELECT w.*, u.name, u.city, u.locality, u.phone
        FROM workers w
        JOIN users u ON w.user_id = u.id
        WHERE w.id IN ({placeholder})
    '''
    rows = conn.execute(query, tuple(worker_ids)).fetchall()
    conn.close()
    # Keep the same order as worker_ids
    rows_map = {r['id']: dict(r) for r in rows}
    return [rows_map.get(wid) for wid in worker_ids if rows_map.get(wid)]
