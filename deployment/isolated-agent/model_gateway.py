"""Fixed-destination non-streaming Ollama relay for the local research deployment."""
import json
import requests
from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
UPSTREAM = 'http://host.docker.internal:11434'
MODEL = 'qwen3:4b'
MAX_BODY = 256 * 1024
ALLOWED = {'model', 'messages', 'tools', 'think', 'stream', 'keep_alive', 'options', 'format'}


def relay(method, path, **kwargs):
    with requests.Session() as session:
        session.trust_env = False
        return session.request(method, UPSTREAM + path, allow_redirects=False, **kwargs)


@app.get('/health')
def health():
    try:
        response = relay('GET', '/api/tags', timeout=5)
        response.raise_for_status()
        models = response.json().get('models', [])
        if not any(m.get('name') == MODEL or m.get('model') == MODEL for m in models):
            raise HTTPException(503, 'Approved model unavailable')
    except (requests.RequestException, ValueError):
        raise HTTPException(503, 'Local model unavailable') from None
    return {'status': 'online', 'model': MODEL}


def chat_upstream(body):
    try:
        response = relay('POST', '/api/chat', json=body, timeout=(5, 180))
        if response.status_code != 200:
            raise HTTPException(502, 'Model request failed')
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError('Invalid response')
        return result
    except (requests.RequestException, ValueError):
        raise HTTPException(502, 'Local model communication failed') from None


@app.post('/api/chat')
async def chat(request: Request):
    # No arbitrary destination or Ollama management APIs.
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BODY:
            raise HTTPException(413, 'Model request too large')
        raw.extend(chunk)
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise HTTPException(400, 'Invalid model request') from None
    if not isinstance(body, dict) or set(body) - ALLOWED:
        raise HTTPException(400, 'Unsupported model request fields')
    if body.get('model') != MODEL or body.get('stream', False) is not False:
        raise HTTPException(403, 'Only approved non-streaming model requests permitted')
    if not isinstance(body.get('messages'), list):
        raise HTTPException(400, 'Messages required')
    body['stream'] = False
    return await run_in_threadpool(chat_upstream, body)
