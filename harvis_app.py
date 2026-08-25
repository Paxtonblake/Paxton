from flask import Flask, render_template, request, jsonify, abort
import os
import re
import json
import math
import html
from pathlib import Path
from difflib import SequenceMatcher
import urllib.request

app = Flask(__name__, static_folder='static', template_folder='templates')

# Simple site index used by Harvis to answer questions about the website
SITE_ROOT = Path(__file__).parent.resolve()
TEXT_EXTENSIONS = {'.html', '.htm', '.css', '.js', '.txt'}

# Global index state
SITE_FILES = {}
INVERTED = {}          # token -> {file:tf}
DOC_LENGTHS = {}       # file -> total tokens
DOC_FREQ = {}          # token -> df
N_DOCS = 0

_word_re = re.compile(r"[a-zA-Z0-9#@\-']+")


def tokenize(text):
    return [w.lower() for w in _word_re.findall(text)]


def build_index():
    global SITE_FILES, INVERTED, DOC_LENGTHS, DOC_FREQ, N_DOCS
    SITE_FILES = {}
    for root, dirs, filenames in os.walk(SITE_ROOT):
        if any(part in ("venv", "env", "node_modules", "__pycache__", ".git") for part in Path(root).parts):
            continue
        for name in filenames:
            ext = Path(name).suffix.lower()
            if ext in TEXT_EXTENSIONS:
                path = Path(root) / name
                try:
                    text = path.read_text(encoding='utf-8', errors='ignore')
                    key = str(path.relative_to(SITE_ROOT)).replace('\\', '/')
                    SITE_FILES[key] = text
                except Exception:
                    pass

    INVERTED = {}
    DOC_LENGTHS = {}
    DOC_FREQ = {}
    for fname, content in SITE_FILES.items():
        tokens = tokenize(content)
        DOC_LENGTHS[fname] = len(tokens)
        counts = {}
        seen = set()
        for t in tokens:
            counts[t] = counts.get(t, 0) + 1
            seen.add(t)
        for t, c in counts.items():
            INVERTED.setdefault(t, {})[fname] = c
        for t in seen:
            DOC_FREQ[t] = DOC_FREQ.get(t, 0) + 1

    N_DOCS = len(SITE_FILES)
    # expose
    globals().update(dict(SITE_FILES=SITE_FILES, INVERTED=INVERTED, DOC_LENGTHS=DOC_LENGTHS, DOC_FREQ=DOC_FREQ, N_DOCS=N_DOCS))


# initial build
build_index()


# Helper: TF-IDF scoring

def tfidf_score(query_tokens, fname):
    score = 0.0
    for t in query_tokens:
        tf = INVERTED.get(t, {}).get(fname, 0)
        if tf == 0:
            continue
        df = DOC_FREQ.get(t, 0)
        idf = math.log((N_DOCS + 1) / (df + 1)) + 1.0
        score += (tf / DOC_LENGTHS.get(fname, 1)) * idf
    return score


def fuzzy_ratio(a, b):
    return SequenceMatcher(None, a, b).ratio()


def top_matches_advanced(query, top_n=5):
    qtokens = [t for t in tokenize(query) if len(t) > 1]
    if not qtokens:
        return []
    scores = {}
    # consider candidate files from inverted index union of token matches
    candidates = set()
    for t in qtokens:
        candidates.update(INVERTED.get(t, {}).keys())
    # fallback to all files if nothing matched
    if not candidates:
        candidates = set(SITE_FILES.keys())
    for f in candidates:
        score = tfidf_score(qtokens, f)
        # small fuzzy boost based on filename
        fname = f.lower()
        fr = fuzzy_ratio(query.lower(), fname)
        score = score + fr * 0.4
        scores[f] = score
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return [f for f, s in ranked[:top_n]]


def extract_snippets(fname, query, max_chars=350):
    content = SITE_FILES.get(fname, '')
    if not content:
        return ''
    q = query.strip()
    idx = content.lower().find(q.lower())
    if idx == -1:
        for token in tokenize(query):
            idx = content.lower().find(token)
            if idx != -1:
                break
    if idx == -1:
        snippet = content[:max_chars]
    else:
        start = max(0, idx - 120)
        snippet = content[start:start + max_chars]
    snippet = re.sub(r"\s+", " ", snippet).strip()
    return snippet


def extract_css_variables():
    css = SITE_FILES.get('css/style.css', '')
    vars = {}
    for match in re.finditer(r'--([a-zA-Z0-9_\-]+)\s*:\s*([^;]+);', css):
        vars[match.group(1)] = match.group(2).strip()
    return vars


def has_dark_mode():
    js = SITE_FILES.get('js/app.js', '')
    css = SITE_FILES.get('css/style.css', '')
    return ('dark-mode' in js) or ('body.dark-mode' in css) or ('dark-mode' in css)


@app.route('/')
def index():
    return render_template('harvis.html')


@app.route('/reindex', methods=['POST'])
def reindex():
    try:
        build_index()
        return jsonify({'status': 'ok', 'files_indexed': len(SITE_FILES)})
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/view')
def view_file():
    fname = request.args.get('file', '')
    query = request.args.get('q', '')
    # sanitize
    if fname not in SITE_FILES:
        abort(404)
    content = SITE_FILES[fname]
    safe = html.escape(content)
    if query:
        # highlight occurrences (case-insensitive)
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        safe = pattern.sub(lambda m: f"<mark>{m.group(0)}</mark>", safe)
    return render_template('view_file.html', filename=fname, content=safe)


@app.route('/chat', methods=['POST'])
def chat():
    data = request.get_json() or {}
    message = (data.get('message') or '').strip()
    if not message:
        return jsonify({'reply': "Harvis: Please type a question about the website."})

    lower = message.lower()
    replies = []

    # Colors / theme intent
    if any(k in lower for k in ['color', 'colour', 'palette', 'royal', 'purple', 'gold', 'theme']):
        vars = extract_css_variables()
        palette = {}
        for k in ['bg', 'bg-strong', 'primary', 'primary-dark', 'text', 'text-muted', 'card-bg']:
            v = vars.get(k)
            if v:
                palette[k] = v
        if palette:
            lines = [f"--{k}: {v}" for k, v in palette.items()]
            replies.append("Harvis: Found the site's color variables:\n" + '\n'.join(lines))
        else:
            replies.append("Harvis: I couldn't find the CSS variables in css/style.css, but I can still search the files for color info.")

    # Dark mode intent
    if 'dark mode' in lower or 'dark-mode' in lower or 'darkmode' in lower:
        if has_dark_mode():
            replies.append("Harvis: Dark mode is implemented. The site toggles a 'dark-mode' class and has CSS/JS rules to style it.")
        else:
            replies.append("Harvis: I don't detect a dedicated dark-mode implementation in the site's JS/CSS. I can add one if you'd like.")

    # Retrieval
    matches = top_matches_advanced(message, top_n=6)
    files_out = []
    if matches:
        for m in matches:
            snippet = extract_snippets(m, message)
            files_out.append({'file': m, 'snippet': snippet, 'view_url': f"/view?file={urllib.request.quote(m)}&q={urllib.request.quote(message)}"})
        replies.append(f"Harvis: I located {len(files_out)} files that may help — showing snippets and links.")
    else:
        replies.append("Harvis: I couldn't find direct matches. Try asking about 'colors', 'dark mode', 'cards', or 'images'.")

    # Optional: use OpenAI if API key provided
    openai_key = os.environ.get('OPENAI_API_KEY')
    llm_answer = None
    if openai_key and files_out:
        try:
            # Prepare a short context from top snippets
            ctx = '\n\n'.join([f"File: {f['file']}\n{f['snippet']}" for f in files_out[:4]])
            prompt = (
                f"You are Harvis, a helpful assistant about a static website. Use the context below from local files to answer the question.\n\n"
                f"Context:\n{ctx}\n\nQuestion: {message}\n\nAnswer concisely and reference files if needed."
            )
            # Call OpenAI Chat Completions (gpt-3.5-turbo) using simple urllib request
            api_url = 'https://api.openai.com/v1/chat/completions'
            payload = json.dumps({
                'model': 'gpt-3.5-turbo',
                'messages': [{'role': 'system', 'content': 'You are Harvis, a concise website assistant.'},
                             {'role': 'user', 'content': prompt}],
                'max_tokens': 250,
                'temperature': 0.2,
            }).encode('utf-8')
            req = urllib.request.Request(api_url, data=payload, method='POST')
            req.add_header('Content-Type', 'application/json')
            req.add_header('Authorization', f'Bearer {openai_key}')
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp_text = resp.read().decode('utf-8')
                j = json.loads(resp_text)
                if 'choices' in j and len(j['choices']) > 0:
                    llm_answer = j['choices'][0]['message']['content'].strip()
        except Exception:
            llm_answer = None

    final_text = '\n\n'.join(replies)
    result = {'reply': final_text, 'files': files_out}
    if llm_answer:
        result['llm'] = llm_answer

    return jsonify(result)


if __name__ == '__main__':
    print('Harvis chatbot starting. Index contains %d text files.' % len(SITE_FILES))
    app.run(host='127.0.0.1', port=5000, debug=True)
