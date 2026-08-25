Harvis — Local Website Chatbot

What this is
- A simple local chatbot (Harvis) implemented with Flask (Python) that answers questions about the website by searching HTML/CSS/JS files.
- Harvis is offline-friendly and does not call external AI APIs.

Files added
- harvis_app.py       — Flask application + simple search-based QA logic
- templates/harvis.html — Web UI for the chat
- static/harvis.js    — Frontend client logic
- static/harvis.css   — Styles for the chat UI

How it works (overview)
- On startup, harvis_app.py scans the project folder for text files (.html, .css, .js, .txt) and builds a tiny inverted index.
- When you ask a question, Harvis searches the index for best-matching files and returns snippets and quick answers for common intents (colors, dark mode, etc.).

Run locally
1. Install Python 3.8+ if you don't have it.
2. From the project folder (C:\Users\PC\Desktop\food) install Flask:
   pip install flask
3. Start Harvis:
   python harvis_app.py
4. Open http://127.0.0.1:5000 in your browser and chat with Harvis.

Notes & next steps
- This is a practical, fast local assistant. For better natural language answers consider integrating an LLM or embeddings service (OpenAI, local LLMs) and replacing the search layer with a retrieval+generation pipeline.
- If you'd like Harvis to be more proactive (index images, list missing assets, or fix files), tell me which features to add next.
