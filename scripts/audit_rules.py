#!/usr/bin/env python3
"""Sahi Darwaza: static rules audit for the BharatGen Embeddathon 2026.

Checks the repo (the files git would publish: tracked + untracked-but-not-ignored)
against the event rules (docs/RULES_SOURCE.md) and the team's own bans:

  * Param 2 Embedding is the only AI model: no LLM / other embedder / reranker /
    speech / translation / ML language-ID / OCR libraries or browser AI APIs.
  * Only POST /v1/embeddings on the BharatGen host; never /v1/rerank or /v1/score.
  * Every model call goes through sahi.embed (no stray HTTP embedding calls).
  * No secrets in the repo; .env ignored and untracked; .env.example has names only.
  * README lists every model call (once README exists); repo layout per the checklist.
  * Every dependency in deps/*.txt and requirements.txt is credited in docs/CREDITS.md.
  * Knowledge base does not leak the Google-Form test scenarios; test data is not AI-drafted.

It is a static scanner (pure stdlib, no network, no model, no API budget).

Usage:
  python scripts/audit_rules.py            # strict: exit 1 if any ERROR
  python scripts/audit_rules.py --report   # always exit 0 (report only)
  python scripts/audit_rules.py --final    # pre-submission: missing layout items become ERRORs
  python scripts/audit_rules.py --json out.json

Suppress a reviewed false positive by putting  `audit: allow <check-id>`  (in a comment)
on the same line. Suppressed hits are still listed as INFO so nothing is hidden.

Exit codes: 0 clean (or --report), 1 ERROR findings, 2 scanner crashed.
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from dataclasses import asdict, dataclass, field
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DEADLINE = dt.datetime(2026, 12, 17, 21, 0, tzinfo=IST)  # extended from 18:00 to 21:00 (bharatgen.com, 17 Dec)

SELF_FILES = {"scripts/audit_rules.py", "tests/test_rules_audit.py"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"}
BINARY_EXT = {
    ".npy", ".npz", ".sqlite", ".sqlite3", ".db", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
    ".pdf", ".zip", ".gz", ".tar", ".bin", ".pt", ".pth", ".safetensors", ".onnx", ".pkl", ".joblib",
    ".mp3", ".mp4", ".wav", ".ogg", ".webm", ".m4a", ".woff", ".woff2", ".ttf", ".otf", ".parquet",
    ".pptx", ".docx", ".xlsx",
}
MAX_TEXT_BYTES = 8 * 1024 * 1024
PY_EXT = {".py"}
JS_EXT = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte"}
HTML_EXT = {".html", ".htm", ".j2", ".jinja", ".jinja2"}
CONFIG_EXT = {".toml", ".cfg", ".ini", ".yaml", ".yml", ".json", ".sh", ".txt", ".env", ".example"}

# Paths allowed to load the open weights / talk to the model servers.
RUNTIME_MODEL_FILES = ("scripts/local_embed_server.py", "deploy/")
EMBED_HTTP_ALLOWED = (
    "src/sahi/embed/", "scripts/local_embed_server.py", "scripts/probe_api.py",
    "scripts/parity_check.py", "scripts/download_model.py", "scripts/build_index.py", "deploy/",
)

# ---------------------------------------------------------------- banned imports
# module root -> (severity, reason, allowed path prefixes)
BANNED_MODULES: dict[str, tuple[str, str, tuple[str, ...]]] = {}


def _ban(names, sev, reason, allowed=()):
    for n in names.split():
        BANNED_MODULES[n] = (sev, reason, tuple(allowed))


_ban("openai anthropic cohere mistralai mistral ollama groq together replicate voyageai "
     "litellm vllm llama_cpp gpt4all ctransformers google.generativeai google.genai vertexai "
     "langchain langchain_core langchain_community langchain_openai llama_index llamaindex "
     "haystack dspy guidance instructor sarvamai", "ERROR", "LLM / hosted-AI client (only Param 2 Embedding may run)")
_ban("sentence_transformers fastembed txtai model2vec gensim flair inltk chromadb "
     "InstructorEmbedding FlagEmbedding", "ERROR", "other embedding model / model-backed library",
     RUNTIME_MODEL_FILES)
_ban("transformers", "ERROR", "transformers may only load Param 2 in the local runtime server",
     RUNTIME_MODEL_FILES)
_ban("torch", "WARN", "torch outside the runtime server: make sure no other model is loaded",
     RUNTIME_MODEL_FILES + ("scripts/parity_check.py", "scripts/download_model.py"))
_ban("huggingface_hub", "WARN", "HF hub client outside the runtime/download scripts",
     RUNTIME_MODEL_FILES + ("scripts/download_model.py",))
_ban("onnxruntime ctranslate2 tensorflow keras jax flax tflite_runtime mlx", "ERROR",
     "ML inference runtime (no model other than Param 2 may run)")
_ban("langdetect langid fasttext fasttext_langdetect gcld3 cld3 pycld3 pycld2 cld2 lingua "
     "polyglot ftlangdetect", "ERROR", "ML language identification (use Unicode script rules)")
_ban("spacy stanza textblob nltk_data", "ERROR", "NLP library with trained models")
_ban("nltk", "WARN", "nltk: rule-based parts are fine; nltk.download()/trained models are not")
_ban("whisper faster_whisper whisperx vosk speech_recognition speechbrain pyannote nemo "
     "deepspeech torchaudio pyttsx3 gtts TTS", "ERROR", "speech recognition / synthesis model")
_ban("googletrans deep_translator translate argostranslate argos_translate IndicTrans "
     "indictrans indictrans2 IndicTransToolkit IndicTransTokenizer translators "
     "mtranslate easynmt", "ERROR", "translation model / API")
_ban("easyocr pytesseract paddleocr doctr", "ERROR", "OCR model")

DIST_TO_MODULE = {  # banned pip distribution names -> treated like the module
    "openai-whisper": "whisper", "google-generativeai": "google.generativeai", "google-genai": "google.genai",
    "llama-index": "llama_index", "llama-cpp-python": "llama_cpp", "sentence-transformers": "sentence_transformers",
    "fasttext-wheel": "fasttext", "fasttext-langdetect": "fasttext_langdetect", "lingua-language-detector": "lingua",
    "deep-translator": "deep_translator", "faster-whisper": "faster_whisper", "speechrecognition": "speech_recognition",
    "paddleocr": "paddleocr", "python-doctr": "doctr", "langchain-openai": "langchain_openai",
    "langchain-community": "langchain_community", "langchain-core": "langchain_core",
    "huggingface-hub": "huggingface_hub", "tflite-runtime": "tflite_runtime", "flag-embedding": "FlagEmbedding",
    "argostranslate": "argostranslate", "pycld2": "pycld2", "gcld3": "gcld3",
}

# ---------------------------------------------------------------- string patterns (code only, comments stripped)
CODE_PATTERNS = [
    # (check-id, severity, regex, message)
    ("banned-endpoint", "ERROR", re.compile(r"/(?:v\d+/)?(?:rerank|score)(?=[\"'`\s?/)#]|$)"),
     "reference to the /rerank or /score endpoint (team ban; only /v1/embeddings)"),
    ("banned-endpoint", "ERROR", re.compile(
        r"/(?:v\d+/)?(?:chat/completions|completions|chat|generate|audio/\w+|images/\w+|moderations|responses)(?=[\"'`\s?/)]|$)"),
     "LLM/audio/image endpoint path"),
    ("banned-endpoint", "ERROR", re.compile(r"/api/(?:generate|chat|embeddings|embed)(?=[\"'`\s?/)]|$)"),
     "Ollama-style model endpoint path"),
    ("rerank-name", "WARN", re.compile(r"(?i)re-?rank"),
     "'rerank' wording in code: rename (e.g. 'rescore') so judges don't read it as a re-ranker model"),
    ("browser-ai", "ERROR", re.compile(r"\b(?:webkit)?SpeechRecognition\b"), "browser speech recognition (a model)"),
    ("browser-ai", "ERROR", re.compile(r"\bSpeechGrammarList\b"), "browser speech recognition (a model)"),
    ("browser-ai", "WARN", re.compile(r"\bspeechSynthesis\b|\bSpeechSynthesisUtterance\b"),
     "browser text-to-speech: Chrome's Google voices are cloud neural TTS (a second model); avoid"),
    ("browser-ai", "ERROR", re.compile(r"(?i)\btranslator\b"), "translator (translation model/API)"),
    ("browser-ai", "ERROR", re.compile(r"\bai\.(?:languageModel|summarizer|writer|rewriter|translator|languageDetector)\b"),
     "Chrome built-in AI API"),
    ("browser-ai", "ERROR", re.compile(
        r"\b(?:LanguageModel|LanguageDetector|Summarizer|Rewriter|Proofreader)\s*\.\s*(?:create|availability|capabilities)\b"),
     "Chrome built-in AI API"),
    ("browser-ai", "ERROR", re.compile(r"\bWriter\s*\.\s*create\b|\bwindow\.ai\b|\bself\.ai\b|\bnavigator\.ml\b"),
     "browser AI / WebNN API"),
    ("browser-ai", "ERROR", re.compile(
        r"@tensorflow|tfjs|onnxruntime-web|\bort\.InferenceSession\b|@xenova/transformers|@huggingface/transformers|\bml5\b|@mediapipe|mediapipe"),
     "in-browser ML runtime/model"),
    ("browser-ai", "ERROR", re.compile(r"translate\.google|translate_a/element\.js|google\.translate|goog-te"),
     "Google Translate widget/API"),
    ("model-loading", "ERROR", re.compile(r"\b(?:hf_hub_download|snapshot_download)\s*\("),
     "model download outside the runtime server"),
    ("model-loading", "ERROR", re.compile(r"\.from_pretrained\s*\(|\bpipeline\s*\(\s*[\"'](?:text|feature|sentence|zero|token|translation|summari|automatic|fill)"),
     "loads a model (from_pretrained/pipeline) outside the runtime server"),
    ("model-loading", "ERROR", re.compile(r"\btorch\.hub\.load\s*\(|\bnltk\.download\s*\("), "downloads a model"),
    ("trained-classifier", "ERROR", re.compile(
        r"\b(?:LogisticRegression(?:CV)?|LinearSVC|SVC|SGDClassifier|RidgeClassifier(?:CV)?|MLPClassifier|"
        r"RandomForestClassifier|GradientBoostingClassifier|HistGradientBoosting\w*|DecisionTreeClassifier|ExtraTreesClassifier|"
        r"LinearDiscriminantAnalysis|GaussianNB|MultinomialNB|ComplementNB|Perceptron|CalibratedClassifierCV)\b|"
        r"\b(?:sklearn\.(?:linear_model|svm|neural_network|ensemble|tree|naive_bayes|discriminant_analysis)|xgboost|lightgbm|catboost)\b"),
     "trained classifier on top of the vectors = a second learned model (safest: kNN/centroid similarity only)"),
    ("knn-optics", "WARN", re.compile(r"\bKNeighborsClassifier\b|\bNearestCentroid\b"),
     "sklearn 'classifier' class: fine in substance (similarity vote) but prefer plain numpy dot products for optics"),
    ("whatsapp", "INFO", re.compile(r"wa\.me/|api\.whatsapp\.com|whatsapp://"),
     "WhatsApp share link: user-initiated link only (no API); use the masked slip for sensitive doors"),
    ("voice-note", "INFO", re.compile(r"\bMediaRecorder\b|\bgetUserMedia\b"),
     "audio recording present: OK only as a raw attachment, never transcribed"),
]
MODEL_LOADING_ALLOWED = RUNTIME_MODEL_FILES + ("scripts/download_model.py", "scripts/parity_check.py")

OTHER_MODEL_IDS = re.compile(
    r"(?i)(all-MiniLM|\bMiniLM\b|\bmpnet\b|\bbge-[a-z0-9]|\bmultilingual-e5|\be5-(?:small|base|large|mistral)|\bgte-[a-z]|"
    r"\bLaBSE\b|\bmuril\b|indic-?bert|xlm-roberta|distilbert|bert-base|\bgpt-?(?:3|4|4o|5|o1|o3)\b|\bllama-?\d|\bgemma\b|"
    r"\bmistral-|\bmixtral\b|\bqwen\d?\b|\bphi-[234]\b|\bwhisper-|IndicTrans|\bnllb\b|m2m100|\bmbart\b|\bsarvam-|"
    r"\bkrutrim\b|\bairavata\b|text-embedding-|jina-embeddings|nomic-embed|\bvoyage-|\bclaude-\d|\bgemini-|"
    r"\bcohere\b|embed-multilingual)")
MODEL_FIELD = re.compile(r"""["']model["']\s*[:=]\s*["']([^"']+)["']|\bmodel\s*=\s*["']([^"']+)["']""")
ALLOWED_MODEL_VALUES = {"param2-embedding", "bharatgenai/param2-embedding-1.4b"}

URL_RE = re.compile(r"https?://[^\s\"'<>`)\]}]+")
BHARATGEN_API_HOST = re.compile(r"(?i)https?://(api[-\w]*\.bharatgen\.com)(/[^\s\"'<>`)\]}]*)?")
ALLOWED_BG_PATHS = {"", "/", "/v1", "/v1/", "/v1/embeddings"}
EMBEDDINGS_PATH = re.compile(r"[\"'`/]embeddings[\"'`]|/v1/embeddings")
HTTP_PY_MODULES = {"httpx", "requests", "urllib3", "aiohttp", "http.client", "urllib.request", "pycurl", "httplib2"}
JS_NET = re.compile(r"\b(?:fetch|axios\.\w+|XMLHttpRequest|sendBeacon|EventSource|WebSocket)\s*\(\s*([\"'`])(https?://[^\"'`]+)")
EXTERNAL_SCRIPT = re.compile(r"<(?:script|link)[^>]+(?:src|href)\s*=\s*[\"'](https?:)?//", re.I)

# ---------------------------------------------------------------- secrets
SECRET_PATTERNS = [
    ("secret", "ERROR", re.compile(r"Bearer\s+(?![\"'{$<(\[]|\.\.\.)[A-Za-z0-9._~+/=-]{16,}"), "hard-coded Bearer token"),
    ("secret", "ERROR", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"), "Hugging Face token"),
    ("secret", "ERROR", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "sk-… API key"),
    ("secret", "ERROR", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    ("secret", "ERROR", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub token"),
    ("secret", "ERROR", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "private key"),
    ("secret", "ERROR", re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret|password|hf_token|param_api_key)\b\s*[:=]\s*[\"']([A-Za-z0-9._~+/=-]{16,})[\"']"),
     "hard-coded credential assignment"),
]
KEYED_HEX = re.compile(r"(?i)(?:key|token|secret|passw\w*|auth|bearer)\w*[\"']?\s*[:=]\s*[\"']?(?:Bearer\s+)?[a-f0-9]{32,}\b")

# ---------------------------------------------------------------- Google Form leakage markers
FORM_HARD_MARKERS = [
    (re.compile(r"(?i)quick\s*rupee|क्विक\s*रुपी"), "QuickRupee (form Q2 app name)"),
    (re.compile(r"9\D{0,3}0\D{0,3}0\D{0,3}0\D{0,3}0\D{0,3}1\D{0,3}2\D{0,3}3\D{0,3}4\D{0,3}5"), "90000 12345 (form Q2 phone)"),
    (re.compile(r"(?i)refund\s*help\s*@?\s*ok\s*axis|refundhelp"), "refundhelp@okaxis (form Q3 UPI id)"),
]
# per form question: (strong markers, weak markers); flag if strong>=2 or (strong>=1 and weak>=2) or weak>=4
FORM_STORIES = {
    "Q1": (r"1,20,000|120000|1\.2\s*lakh|1\.20\s*lakh|१,२०,०००|1\.2\s*लाख",
           r"\bcbi\b|सीबीआई|parcel|पार्सल|drugs?\b|ड्रग|video\s*call|वीडियो\s*कॉल|verify"),
    "Q2": (r"quick\s*rupee|9000012345|90000\s*12345|30,000|30000",
           r"loan\s*app|लोन\s*ऐप|morph|मॉर्फ|contacts|कॉन्टैक्ट|5,000|5000"),
    "Q3": (r"refundhelp|okaxis|2,000|2000\b",
           r"\bupi\b|यूपीआई|\bpin\b|पिन|receive|मिलेंगे|milenge"),
    "Q4": (r"10,000|10000|12\s*days|12\s*din|12\s*दिन|बारह\s*दिन",
           r"\batm\b|एटीएम|cash|कैश|नकद|deduct|कट"),
    "Q5": (r"2\s*months|2\s*mahine|दो\s*महीने|2\s*महीने|next\s*week|agle\s*hafte|अगले\s*हफ्ते",
           r"contractor|thekedar|ठेकेदार|construction|site|wages|mazdoori|मजदूरी|मज़दूरी"),
    "Q6": (r"(?!x)x",
           r"drink|sharab|शराब|beat|maar|मार|in-?laws|sasural|ससुराल|parents|maayke|मायके|scared|darr|डर"),
    "Q7": (r"crowded\s*bus|bheed|भीड़",
           r"\bbus\b|बस|pocket|jeb|जेब|this\s*morning|subah|सुबह"),
    "Q8": (r"18,000|18000|soap|sabun|साबुन",
           r"ordered|online|box|डिब्बा|seller|refund|रिफंड"),
    "Q9": (r"40,000|40000|3\s*months|3\s*mahine|तीन\s*महीने|3\s*महीने",
           r"landlord|makan\s*malik|मकान\s*मालिक|deposit|डिपॉजिट|flat|फ्लैट"),
    "Q10": (r"2\s*weeks|do\s*hafte|दो\s*हफ्ते|2\s*hafte|twice|do\s*baar|दो\s*बार",
            r"garbage|kachra|कचरा|lane|gali|गली|smell|badbu|बदबू"),
    "Q11": (r"\bstick\b|lathi|danda|डंडा|लाठी|parking|पार्किंग",
            r"neighbou?r|padosi|पड़ोसी|brother|bhai|भाई|kill|jaan\s*se|जान\s*से"),
    "Q12": (r"9[- ]?year|9\s*saal|9\s*साल|nau\s*saal|नौ\s*साल|8\s*pm|8\s*baje|8\s*बजे|आठ\s*बजे",
            r"\bson\b|beta|बेटा|play|khel|खेल|school|स्कूल"),
    "Q13": (r"5,000|5000",
            r"refus|mana|मना|register|likh|लिख|station|thana|थान|bribe|rishwat|रिश्वत"),
    "Q14": (r"own\s*name|apne\s*naam|अपने\s*नाम|naam\s*par|नाम\s*पर|नाम\s*कर",
            r"\bson\b|beta|बेटा|elderly|buzurg|बुजुर्ग|food|khana|खाना|leave|nikal|निकल"),
    "Q15": (r"instagram|इंस्टाग्राम",
            r"fake|फर्जी|नकली|photos?|फोटो|friends|dost|दोस्त|money|paise|पैसे"),
    "Q16": (r"dubai|दुबई|25,000|25000",
            r"job\s*agency|agency|एजेंसी|naukri|नौकरी|\bjob\b"),
    "Q17": (r"14,000|14000|1,500|1500\b",
            r"electricity|bijli|बिजली|\bbill\b|बिल|meter|मीटर"),
    "Q18": (r"4\s*years|4\s*saal|चार\s*साल|4\s*साल|possession|kabza|कब्ज़ा|कब्जा",
            r"builder|बिल्डर|flat|फ्लैट"),
}
FORM_STORIES_RE = {q: (re.compile(s, re.I), re.compile(w, re.I)) for q, (s, w) in FORM_STORIES.items()}


# ================================================================= data model
@dataclass
class Finding:
    severity: str          # ERROR | WARN | INFO
    check: str
    path: str = ""
    line: int = 0
    message: str = ""
    hint: str = ""

    def loc(self) -> str:
        if not self.path:
            return "-"
        return f"{self.path}:{self.line}" if self.line else self.path


@dataclass
class Audit:
    root: Path
    final: bool = False
    findings: list[Finding] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    inventory: dict = field(default_factory=dict)

    def add(self, severity, check, path="", line=0, message="", hint="", text_line: str | None = None):
        if text_line is not None and _suppressed(text_line, check):
            self.findings.append(Finding("INFO", check, path, line, f"[suppressed by pragma] {message}", ""))
            return
        self.findings.append(Finding(severity, check, path, line, message, hint))

    def read(self, rel: str) -> str | None:
        p = self.root / rel
        try:
            if p.suffix.lower() in BINARY_EXT or p.stat().st_size > MAX_TEXT_BYTES:
                return None
            data = p.read_bytes()
        except OSError:
            return None
        if b"\x00" in data[:4096]:
            return None
        return data.decode("utf-8", errors="replace")


def _suppressed(text_line: str, check: str) -> bool:
    m = re.search(r"audit:\s*allow\s*([\w-]*)", text_line)
    return bool(m) and (not m.group(1) or m.group(1) == check)


def _under(rel: str, prefixes) -> bool:
    return any(rel == p or rel.startswith(p) for p in prefixes)


# ================================================================= file listing
def list_files(root: Path) -> tuple[list[str], bool]:
    """Files git would publish (tracked + untracked not ignored). Falls back to a walk."""
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"],
                             capture_output=True, check=True, timeout=60).stdout
        files = sorted({f for f in out.decode("utf-8", "replace").split("\0") if f})
        files = [f for f in files if (root / f).is_file()]
        return files, True
    except Exception:
        pass
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/")
            if rel == ".env" or (rel.startswith(".env.") and rel != ".env.example"):
                continue
            files.append(rel)
    return sorted(files), False


def git(root: Path, *args, timeout=60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=timeout)


# ================================================================= code helpers
def py_code_lines(src: str) -> list[str]:
    """Source lines with comments and docstrings/bare string statements blanked (line numbers kept)."""
    lines = src.splitlines()
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return [ln.split("#", 1)[0] for ln in lines]
    out = list(lines)

    def blank(srow, scol, erow, ecol):
        for r in range(srow, erow + 1):
            if r - 1 >= len(out):
                break
            s = scol if r == srow else 0
            e = ecol if r == erow else len(out[r - 1])
            out[r - 1] = out[r - 1][:s] + " " * max(0, e - s) + out[r - 1][e:]

    sig = [t for t in toks if t.type not in (tokenize.NL, tokenize.COMMENT, tokenize.ENCODING)]
    for t in toks:
        if t.type == tokenize.COMMENT:
            blank(t.start[0], t.start[1], t.end[0], t.end[1])
    for i, t in enumerate(sig):
        if t.type != tokenize.STRING:
            continue
        prev = sig[i - 1].type if i > 0 else tokenize.NEWLINE
        nxt = sig[i + 1].type if i + 1 < len(sig) else tokenize.NEWLINE
        if prev in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT) and nxt in (tokenize.NEWLINE, tokenize.ENDMARKER):
            blank(t.start[0], t.start[1], t.end[0], t.end[1])
    return out


def js_code_lines(src: str) -> list[str]:
    def _blank_block(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    src = re.sub(r"/\*.*?\*/", _blank_block, src, flags=re.S)
    return [re.sub(r"(?<![:\"'\\/])//.*$", "", ln) for ln in src.splitlines()]


def html_code_lines(src: str) -> list[str]:
    """Keep only <script> bodies, inline on* handlers and tags; blank comments and prose."""
    def _blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    src = re.sub(r"<!--.*?-->", _blank, src, flags=re.S)
    keep = [False] * (len(src) + 1)
    for m in re.finditer(r"<script\b[^>]*>(.*?)</script>", src, flags=re.S | re.I):
        for k in range(m.start(), m.end()):
            keep[k] = True
    for m in re.finditer(r"<[a-zA-Z][^>]*>", src):  # tags + attributes (src=, onclick=)
        for k in range(m.start(), m.end()):
            keep[k] = True
    chars = [c if (keep[i] or c == "\n") else " " for i, c in enumerate(src)]
    return js_code_lines("".join(chars))


def ipynb_code(src: str) -> str:
    try:
        nb = json.loads(src)
    except Exception:
        return ""
    cells = nb.get("cells", [])
    parts = []
    for c in cells:
        if c.get("cell_type") == "code":
            s = c.get("source", "")
            parts.append("".join(s) if isinstance(s, list) else str(s))
    return "\n".join(parts)


# ================================================================= checks
def check_layout(a: Audit):
    sev = "ERROR" if a.final else "WARN"
    need = [
        ("README.md", "README: what it does, for whom, how to run, every model call, results, languages, credits"),
        (".env.example", "variable names only"),
        (".gitignore", "must list .env"),
        ("src", "all code incl. front end"),
        ("evaluation", "test queries, outputs, results"),
        ("extra", "optional: slides, screenshots, demo video"),
    ]
    for rel, why in need:
        p = a.root / rel
        if not p.exists():
            a.add(sev if rel != "extra" else "INFO", "layout", rel, 0, f"missing {rel}", why)
        elif p.is_dir() and not any(x for x in p.rglob("*") if x.is_file() and ".gitkeep" not in x.name
                                     and "__pycache__" not in x.parts):
            a.add("INFO" if rel == "extra" else sev, "layout", rel, 0, f"{rel}/ is empty (git will not publish an empty dir)", why)
    if not (a.root / "requirements.txt").exists() and not (a.root / "package.json").exists():
        a.add(sev, "layout", "requirements.txt", 0, "missing requirements.txt (checklist: requirements.txt or package.json)")
    ev = a.root / "evaluation"
    if ev.is_dir():
        names = " ".join(str(p.relative_to(a.root)) for p in ev.rglob("*") if p.is_file()).lower()
        if "report" not in names and "readme" not in names:
            a.add(sev, "evaluation", "evaluation", 0,
                  "no evaluation report yet (checklist: test queries, what the product returned, how often it was right, keyword-search comparison)")


def check_gitignore_env(a: Audit, in_git: bool):
    gi = a.root / ".gitignore"
    txt = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
    if not re.search(r"(?m)^\s*/?\.env\s*$", txt) and not re.search(r"(?m)^\s*/?\.env\*?\s*$", txt):
        a.add("ERROR", "gitignore", ".gitignore", 0, ".gitignore does not list .env (checklist requirement)")
    if not in_git:
        return
    tracked = git(a.root, "ls-files", "-z").stdout.decode("utf-8", "replace").split("\0")
    for f in tracked:
        base = f.rsplit("/", 1)[-1]
        if base == ".env" or (base.startswith(".env.") and base != ".env.example") or base.endswith(".env"):
            a.add("ERROR", "secret-file", f, 0, "env file is tracked by git: remove it (git rm --cached) and rotate the key")
        if re.search(r"(?i)(credentials?.*\.json|\.pem$|\.key$|id_rsa|\.netrc$|hf_token)", base):
            a.add("ERROR", "secret-file", f, 0, "credential-like file is tracked by git")
    if not re.search(r"(?m)^\s*(\*\.sw\?|\.\*\.sw\?|\*\.swp|\.\*\.swp|\*\.sw\[a-p\])\s*$", txt):
        a.add("WARN", "gitignore", ".gitignore", 0, ".gitignore lacks editor swap patterns ('*.sw?', '.*.sw?', '*~'): "
              "a vim swap of .env ('..env.swp') was seen in the repo at 06:19 and it is NOT ignored")
    if (a.root / ".env").exists():
        r = git(a.root, "check-ignore", "-q", ".env")
        if r.returncode != 0:
            a.add("ERROR", "gitignore", ".env", 0, ".env exists but git does NOT ignore it")


def check_env_example(a: Audit):
    p = a.root / ".env.example"
    if not p.exists():
        return
    for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)$", ln)
        if not m:
            continue
        name, val = m.group(1), m.group(2).strip().strip("\"'")
        if re.search(r"KEY|TOKEN|SECRET|PASSWORD", name) and val and not re.match(r"(?i)^(<.*>|your|changeme|xxx|\.\.\.)", val):
            a.add("ERROR", "secret", ".env.example", i, f"{name} has a value in .env.example (names only!)")
        if name == "SAHI_ALLOW_API" and val == "1":
            a.add("WARN", "budget", ".env.example", i, "SAHI_ALLOW_API=1 in the example env: a copy would spend API budget")


def _real_secret_values(a: Audit) -> dict[str, str]:
    vals = {}
    envf = a.root / ".env"
    if envf.exists():
        for ln in envf.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*(?:export\s+)?([A-Za-z0-9_]+)\s*=\s*(.*)$", ln)
            if m and re.search(r"(?i)key|token|secret|password", m.group(1)):
                v = m.group(2).strip().strip("\"'")
                if len(v) >= 8:
                    vals[m.group(1)] = v
    for name in ("PARAM_API_KEY", "BHARATGEN_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
        v = os.environ.get(name, "")
        if len(v) >= 8:
            vals.setdefault(name, v)
    return vals


def check_secrets(a: Audit, in_git: bool):
    real = _real_secret_values(a)
    for rel in a.files:
        base = rel.rsplit("/", 1)[-1]
        if re.search(r"(?i)^\..*\.sw[a-p]$|\.sw[a-p]$|~$|^\.#|\.bak$|\.orig$", base):
            a.add("ERROR" if "env" in base.lower() else "WARN", "secret-file", rel, 0,
                  "editor swap/backup file is visible to git (a vim swap of .env holds the API key in clear text)",
                  "add '*.sw?', '.*.sw?', '*~', '*.bak' to .gitignore; never 'git add .' while an editor has .env open")
        if real:  # byte-level search, binary files included (swap files, sqlite, notebooks)
            try:
                p = a.root / rel
                if p.stat().st_size <= 64 * 1024 * 1024:
                    blob = p.read_bytes()
                    for name, val in real.items():
                        if val.encode() in blob:
                            a.add("ERROR", "secret-leak", rel, 0, f"contains the REAL value of {name} (value not printed)",
                                  "remove it now; if it was ever committed/pushed, ask for a new key")
            except OSError:
                pass
        txt = a.read(rel)
        if txt is None:
            continue
        if rel in SELF_FILES:
            continue
        for i, ln in enumerate(txt.splitlines(), 1):
            if len(ln) > 5000:
                ln = ln[:5000]
            for cid, sev, rx, msg in SECRET_PATTERNS:
                mm = rx.search(ln)
                if mm:
                    if rel.startswith("tests/") and re.search(r"(?i)test|fake|dummy|example|not[-_]?real|do-not|xxx", mm.group(0)):
                        a.add("WARN", cid, rel, i, f"{msg}: looks like a fake test value; prefer a format that no "
                              "secret scanner mistakes for a real key (e.g. 'TEST-KEY-NOT-REAL')", text_line=ln)
                    else:
                        a.add(sev, cid, rel, i, msg, "read keys from env vars only", text_line=ln)
            if KEYED_HEX.search(ln) and not re.search(r"(?i)sha256|sha1|md5|hash|digest|revision|commit", ln):
                a.add("WARN", "secret", rel, i, "long hex string next to a key/token word", text_line=ln)
    if in_git and real:
        revs = git(a.root, "rev-list", "--all").stdout.decode().split()
        if revs:
            for name, val in real.items():
                r = git(a.root, "grep", "-l", "-F", "-e", val, *revs[:200], timeout=120)
                if r.returncode == 0 and r.stdout.strip():
                    a.add("ERROR", "secret-leak", "(git history)", 0,
                          f"the REAL value of {name} is in git history (value not printed)",
                          "rewrite history before pushing / get a new key")


def _imports_from_ast(tree) -> list[tuple[str, int]]:
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for al in node.names:
                mods.append((al.name, node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.append((node.module, node.lineno))
            for al in node.names:  # from google import generativeai
                mods.append((f"{node.module}.{al.name}", node.lineno))
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name in ("import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant) \
                    and isinstance(node.args[0].value, str):
                mods.append((node.args[0].value, node.lineno))
    return mods


def _match_banned(mod: str):
    parts = mod.split(".")
    for k in range(len(parts), 0, -1):
        key = ".".join(parts[:k])
        if key in BANNED_MODULES:
            return key, BANNED_MODULES[key]
    return None, None


def check_python(a: Audit, rel: str, src: str, lines: list[str]):
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        a.add("WARN", "parse", rel, e.lineno or 0, f"cannot parse Python ({e.msg}); checked by regex only")
        return
    for mod, ln in _imports_from_ast(tree):
        key, spec = _match_banned(mod)
        raw = lines[ln - 1] if 0 < ln <= len(lines) else ""
        if key:
            sev, reason, allowed = spec
            if not _under(rel, allowed):
                a.add(sev, "banned-import", rel, ln, f"imports {mod}: {reason}", text_line=raw)
        if (mod in HTTP_PY_MODULES or mod.split(".")[0] in {"httpx", "requests", "urllib3", "aiohttp", "pycurl"}) \
                and not _under(rel, EMBED_HTTP_ALLOWED):
            sev = "INFO" if rel.startswith("tests/") else "WARN"
            a.add(sev, "http-client", rel, ln, f"HTTP client {mod} outside sahi.embed/runtime scripts: "
                  "confirm it never calls a model endpoint", text_line=raw)
    if rel.startswith("tests/"):
        return _key_use_checks(a, rel, src, lines)
    for node in ast.walk(tree):  # default purpose=/instruction= values on function definitions
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args.args + node.args.kwonlyargs
            defaults = [None] * (len(node.args.args) - len(node.args.defaults)) + list(node.args.defaults) \
                + list(node.args.kw_defaults)
            for arg, d in zip(args, defaults):
                if arg.arg in ("purpose", "instruction") and isinstance(d, ast.Constant) and isinstance(d.value, str):
                    a.inventory.setdefault(arg.arg, {}).setdefault(d.value, []).append(f"{rel}:{node.lineno} (default)")
    for node in ast.walk(tree):  # purpose=/instruction= inventory on .embed( calls
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "embed":
            for kw in node.keywords:
                if kw.arg in ("purpose", "instruction") and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    a.inventory.setdefault(kw.arg, {}).setdefault(kw.value.value, []).append(f"{rel}:{node.lineno}")
                elif kw.arg in ("purpose", "instruction") and isinstance(kw.value, ast.Name):
                    a.inventory.setdefault(kw.arg, {}).setdefault(f"<var {kw.value.id}>", []).append(f"{rel}:{node.lineno}")
            a.inventory.setdefault("embed_calls", []).append(f"{rel}:{node.lineno}")
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and re.match(r"Q_[A-Z_]+$|.*INSTRUCTION.*", node.targets[0].id) \
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            a.inventory.setdefault("instruction_constants", {})[node.targets[0].id] = node.value.value
    _key_use_checks(a, rel, src, lines)


def _key_use_checks(a: Audit, rel: str, src: str, lines: list[str]):
    """env-var reads of the API key/base outside the embed client; risky backend defaults."""
    for i, ln in enumerate(lines, 1):
        if re.search(r"PARAM_API_KEY|PARAM_API_BASE|BHARATGEN_API_KEY", ln) and not _under(rel, EMBED_HTTP_ALLOWED) \
                and not rel.startswith("tests/"):
            a.add("WARN", "key-use", rel, i, "reads the BharatGen API key/base outside sahi.embed: possible budget-guard bypass",
                  text_line=src.splitlines()[i - 1])
        m = re.search(r"SAHI_EMBED_BACKEND[\"']\s*,\s*[\"'](\w+)[\"']", ln)
        if m and m.group(1) == "api":
            a.add("WARN", "budget", rel, i, "defaults SAHI_EMBED_BACKEND to 'api' (spends the 100-unit budget by default)")
        if m and m.group(1) == "fake" and (rel.startswith("src/sahi/app") or rel.startswith("evaluation")):
            a.add("ERROR", "fake-backend", rel, i, "app/evaluation defaults to the fake (hashing) embedder: results would not come from Param 2")


def _test_sev(rel: str, sev: str) -> str:
    """Strings in tests/ are fixtures or guards, not product code: report, don't fail."""
    return "INFO" if rel.startswith("tests/") and sev in ("ERROR", "WARN") else sev


def _test_msg(rel: str, sev: str, msg: str) -> str:
    return f"{msg} [test file: fixture/guard, not product; reviewed manually]" if rel.startswith("tests/") and sev != "INFO" else msg


NET_PY = re.compile(r"(?m)^\s*(?:import|from)\s+(?:httpx|requests|urllib|urllib3|aiohttp|http\.client|socket|pycurl|httplib2)\b")
NET_JS = re.compile(r"\bfetch\s*\(|XMLHttpRequest|\baxios\b|sendBeacon|\bWebSocket\s*\(|\bEventSource\s*\(")
NET_SENSITIVE = {"banned-endpoint", "embed-bypass", "bharatgen-endpoint"}


def check_code_patterns(a: Audit, rel: str, lines: list[str], raw_lines: list[str], kind: str):
    whole = "\n".join(lines)
    has_net = bool(NET_PY.search(whole)) if kind == "py" else bool(NET_JS.search(whole)) if kind in ("js", "html") else True

    def net_sev(cid, sev, msg):
        # a URL/path string in a file that has no HTTP client is a declaration, not a call
        if cid in NET_SENSITIVE and sev == "ERROR" and not has_net:
            return "WARN", msg + " [no HTTP client in this file: looks declarative; confirm, or add an 'audit: allow' pragma]"
        return sev, msg

    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        raw = raw_lines[i - 1] if i - 1 < len(raw_lines) else ln
        for cid, sev, rx, msg in CODE_PATTERNS:
            if not rx.search(ln):
                continue
            if cid == "model-loading" and _under(rel, MODEL_LOADING_ALLOWED):
                continue
            if cid == "rerank-name" and rel.startswith("tests/"):
                continue
            if cid in ("trained-classifier", "knn-optics") and not rel.startswith("src/"):
                sev = "INFO" if rel.startswith("tests/") else "WARN"
                msg = msg + " [outside src/: OK only as an evaluation baseline, never in the product]"

            sev, msg = net_sev(cid, sev, msg)
            a.add(_test_sev(rel, sev), cid, rel, i, _test_msg(rel, sev, msg), text_line=raw)
        m = OTHER_MODEL_IDS.search(ln)
        if m:
            a.add(_test_sev(rel, "ERROR"), "other-model", rel, i,
                  _test_msg(rel, "ERROR", f"mentions another model id '{m.group(0)}' in code/config"), text_line=raw)
        for mm in MODEL_FIELD.finditer(ln):
            val = (mm.group(1) or mm.group(2) or "").strip()
            if val and val.lower() not in ALLOWED_MODEL_VALUES and not val.startswith("{") and "$" not in val \
                    and re.search(r"[a-z]", val, re.I) and len(val) > 2:
                a.add(_test_sev(rel, "ERROR"), "other-model", rel, i,
                      _test_msg(rel, "ERROR", f"model field set to '{val}' (only param2-embedding allowed)"), text_line=raw)
        for um in BHARATGEN_API_HOST.finditer(ln):
            path = (um.group(2) or "").rstrip(".,;")
            if path not in ALLOWED_BG_PATHS:
                sev, msg = net_sev("bharatgen-endpoint", "ERROR", f"BharatGen API path '{path}' (only /v1/embeddings allowed)")
                a.add(_test_sev(rel, sev), "bharatgen-endpoint", rel, i, _test_msg(rel, sev, msg), text_line=raw)
        if EMBEDDINGS_PATH.search(ln) and not _under(rel, EMBED_HTTP_ALLOWED) and not rel.startswith("tests/"):
            sev, msg = net_sev("embed-bypass", "ERROR", "embeddings endpoint referenced outside sahi.embed / runtime scripts")
            a.add(sev, "embed-bypass", rel, i, msg,
                  "every model call must go through sahi.embed (logged + budget-guarded)", text_line=raw)
        if kind in ("js", "html"):
            for jm in JS_NET.finditer(ln):
                url = jm.group(2)
                if not re.match(r"https?://(localhost|127\.0\.0\.1)", url):
                    a.add("WARN", "js-network", rel, i, f"front end calls external URL {url}", text_line=raw)
        if kind == "html" and EXTERNAL_SCRIPT.search(raw):
            a.add("WARN", "external-asset", rel, i, "external script/stylesheet (contract: no CDNs; could load a 3rd-party widget)",
                  text_line=raw)
        if kind == "py":
            for u in URL_RE.findall(ln):
                if re.match(r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)", u) or "bharatgen.com" in u:
                    continue
                if _under(rel, EMBED_HTTP_ALLOWED) and "huggingface.co" in u:
                    continue
                a.inventory.setdefault("py_urls", set()).add(f"{u} ({rel}:{i})")


def check_dependency_files(a: Audit):
    """Banned packages in requirements/deps; credits for every dep."""
    dep_files = [f for f in a.files if re.match(r"deps/.+\.txt$", f)]
    req_files = [f for f in a.files if re.match(r"(.*/)?requirements[^/]*\.txt$|pyproject\.toml$|package\.json$", f)
                 and not f.startswith("tests/")]
    credits_txt = ""
    cp = a.root / "docs/CREDITS.md"
    if cp.exists():
        credits_txt = cp.read_text(encoding="utf-8", errors="replace").lower()
    norm_credits = re.sub(r"[-_.]", "", credits_txt)
    all_pkgs: dict[str, str] = {}
    for f in dep_files + [r for r in req_files if r.endswith(".txt")]:
        txt = a.read(f) or ""
        for i, ln in enumerate(txt.splitlines(), 1):
            s = ln.split("#", 1)[0].strip()
            if not s or s.startswith("-"):
                continue
            m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", s)
            if not m:
                continue
            pkg = m.group(1)
            all_pkgs.setdefault(pkg, f"{f}:{i}")
            low = pkg.lower()
            mod = DIST_TO_MODULE.get(low, low.replace("-", "_"))
            key, spec = _match_banned(mod)
            if key:
                sev, reason, allowed = spec
                sev2 = ("INFO" if f.startswith("deps/") else "WARN") if allowed else sev
                a.add(sev2, "banned-dependency", f, i, f"dependency {pkg}: {reason}"
                      + (f" (allowed only in {', '.join(allowed)}; keep it out of the app requirements)" if allowed else ""),
                      text_line=ln)
            if f.startswith("deps/") and "#" not in ln:
                a.add("WARN", "credits", f, i, f"{pkg}: no '# licence # why' note (contract format)")
    if all_pkgs and not cp.exists():
        a.add("ERROR", "credits", "docs/CREDITS.md", 0, "dependencies listed but docs/CREDITS.md is missing (OSS must be credited)")
        return
    for pkg, where in sorted(all_pkgs.items()):
        n = re.sub(r"[-_.]", "", pkg.lower())
        if n not in norm_credits:
            path, _, line = where.rpartition(":")
            a.add("ERROR" if a.final else "WARN", "credits", path, int(line), f"{pkg} is not credited in docs/CREDITS.md")
    a.inventory["dependencies"] = sorted(all_pkgs)


def check_requirements_cover_imports(a: Audit):
    req = a.root / "requirements.txt"
    if not req.exists():
        return
    have = set()
    for ln in req.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", ln.split("#", 1)[0])
        if m:
            have.add(re.sub(r"[-_.]", "", m.group(1).lower()))
    mod2dist = {"sklearn": "scikitlearn", "yaml": "pyyaml", "dotenv": "pythondotenv", "rank_bm25": "rankbm25",
                "indic_transliteration": "indictransliteration", "huggingface_hub": "huggingfacehub",
                "multipart": "pythonmultipart", "PIL": "pillow", "faiss": "faisscpu", "jinja2": "jinja2"}
    local = {"sahi", "evaluation", "scripts", "tests", "conftest", "deploy"}
    std = set(getattr(sys, "stdlib_module_names", ()))
    missing: dict[str, str] = {}
    for rel in a.files:
        if not rel.endswith(".py") or not re.match(r"(src|scripts|evaluation)/", rel) or rel in SELF_FILES:
            continue
        try:
            tree = ast.parse(a.read(rel) or "")
        except SyntaxError:
            continue
        for mod, ln in _imports_from_ast(tree):
            top = mod.split(".")[0]
            if top in std or top in local or top.startswith("_"):
                continue
            if rel == "scripts/local_embed_server.py" or rel.startswith("deploy/"):
                continue  # runtime server may have its own requirements (deploy/)
            dist = mod2dist.get(top, re.sub(r"[-_.]", "", top.lower()))
            if dist not in have and top not in ("starlette", "pydantic_core", "anyio", "uvloop"):
                missing.setdefault(top, f"{rel}:{ln}")
    for top, where in sorted(missing.items()):
        path, _, line = where.rpartition(":")
        a.add("WARN", "requirements", path, int(line), f"imports '{top}' but requirements.txt does not list it")


def _jsonl(a: Audit, rel: str):
    txt = a.read(rel)
    if txt is None:
        return []
    rows = []
    for i, ln in enumerate(txt.splitlines(), 1):
        if not ln.strip():
            continue
        try:
            rows.append((i, json.loads(ln)))
        except json.JSONDecodeError:
            a.add("WARN", "data-format", rel, i, "invalid JSON line")
    return rows


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def _grams(s: str, n=3) -> set:
    s = _norm_text(s)
    return {s[k:k + n] for k in range(max(0, len(s) - n + 1))}


def _jacc(x: set, y: set) -> float:
    return len(x & y) / len(x | y) if x and y else 0.0


def form_story_hits(text: str) -> list[str]:
    hits = []
    for q, (srx, wrx) in FORM_STORIES_RE.items():
        s = len({m.group(0).lower() for m in srx.finditer(text)})
        w = len({m.group(0).lower() for m in wrx.finditer(text)})
        if s >= 2 or (s >= 1 and w >= 2) or w >= 4:
            hits.append(q)
    return hits


def check_data(a: Audit):
    kb_files = [f for f in a.files if f.startswith("data/packs/") and not f.endswith(".py") and a.read(f) is not None]
    eval_files = [f for f in a.files if f.startswith("data/eval/") and f.endswith(".jsonl")]
    demo_files = [f for f in a.files if f.startswith("data/demo/")]
    dev_like = [f for f in eval_files if re.search(r"/dev[^/]*\.jsonl$", f)]
    # 1. hard markers from the Google Form
    for rel in kb_files + dev_like + demo_files:
        txt = a.read(rel) or ""
        for i, ln in enumerate(txt.splitlines(), 1):
            for rx, what in FORM_HARD_MARKERS:
                if rx.search(ln):
                    sev = "ERROR" if (rel.startswith("data/packs/") or rel in dev_like) else "WARN"
                    a.add(sev, "form-leak", rel, i, f"contains {what}: Google-Form test scenario leaks into "
                          + ("the knowledge base" if rel.startswith("data/packs/") else "dev/demo data"),
                          "use different fictional identifiers", text_line=ln)
    # 2. same-story overlap in KB examples (and dev)
    ex_path = "data/packs/core/examples.jsonl"
    kb_rows = _jsonl(a, ex_path) if ex_path in a.files else []
    form_q = _form_questions(a)
    story_hits = []
    for i, row in kb_rows:
        t = str(row.get("text", ""))
        hs = form_story_hits(t)
        g = _grams(t)
        for q, qt in form_q.items():
            if _jacc(g, _grams(qt)) >= 0.35 and q not in hs:
                hs.append(q + "~")
        if hs:
            story_hits.append((i, row.get("id", "?"), hs))
    for i, rid, hs in story_hits:
        a.add("WARN", "form-story", ex_path, i, f"example {rid} resembles Google-Form scenario(s) {','.join(hs)}: "
              "same story details would inflate the crowd test score", "rewrite with different amounts/places/details")
    for rel in dev_like:
        for i, row in _jsonl(a, rel):
            hs = form_story_hits(str(row.get("text", "")))
            if hs:
                a.add("WARN", "form-story", rel, i, f"dev item {row.get('id','?')} resembles form scenario(s) {','.join(hs)} "
                      "(thresholds tuned on dev would see the crowd-test stories)")
    # 3. examples schema + AI-drafted count
    n_ai = 0
    for i, row in kb_rows:
        src = row.get("source")
        if not src:
            a.add("WARN", "provenance", ex_path, i, f"example {row.get('id','?')} has no 'source' field")
        if src == "ai-drafted":
            n_ai += 1
    a.inventory["kb_examples"] = len(kb_rows)
    a.inventory["kb_examples_ai_drafted"] = n_ai
    n_ai_other = 0
    for rel in kb_files:
        if rel == ex_path:
            continue
        n_ai_other += len(re.findall(r"(?i)source[\"']?\s*:\s*[\"']?ai-drafted", a.read(rel) or ""))
    a.inventory["kb_other_ai_drafted_marks"] = n_ai_other
    # 4. test data provenance + overlap with KB
    kb_norm = {_norm_text(str(r.get("text", ""))): r.get("id") for _, r in kb_rows}
    kb_grams = [(r.get("id"), _grams(str(r.get("text", "")))) for _, r in kb_rows]
    test_files = [f for f in eval_files if re.search(r"/test[^/]*\.jsonl$", f)]
    dev_norm = {}
    for rel in dev_like:
        for i, row in _jsonl(a, rel):
            dev_norm[_norm_text(str(row.get("text", "")))] = row.get("id")
    for rel in test_files:
        for i, row in _jsonl(a, rel):
            src = str(row.get("source", ""))
            if src not in ("team", "crowd", "in22"):
                a.add("ERROR" if "ai" in src.lower() or not src else "WARN", "test-provenance", rel, i,
                      f"test item {row.get('id','?')} source='{src}' (test data must be human-written: team/crowd/in22)")
            t = str(row.get("text", ""))
            nt = _norm_text(t)
            if nt in kb_norm:
                a.add("ERROR", "test-leak", rel, i, f"test item {row.get('id','?')} is identical to KB example {kb_norm[nt]}")
            elif nt in dev_norm:
                a.add("WARN", "test-leak", rel, i, f"test item {row.get('id','?')} is identical to dev item {dev_norm[nt]}")
            elif len(nt) > 25 and kb_grams:
                g = _grams(t)
                best = max(((_jacc(g, kg), kid) for kid, kg in kb_grams), default=(0, None))
                if best[0] >= 0.8:
                    a.add("WARN", "test-leak", rel, i, f"test item {row.get('id','?')} is a near-copy of KB example {best[1]} "
                          f"(char-3gram Jaccard {best[0]:.2f})")
    # 5. demo items synthetic
    for rel in demo_files:
        if rel.endswith(".jsonl"):
            rows = _jsonl(a, rel)
            bad = [i for i, r in rows if r.get("synthetic") is not True]
            if bad:
                a.add("WARN", "provenance", rel, bad[0], f"{len(bad)} demo items lack \"synthetic\": true")


def _form_questions(a: Audit) -> dict[str, str]:
    p = a.root / "docs/google_form.md"
    if not p.exists():
        return {}
    out = {}
    for m in re.finditer(r"\*\*(Q\d+)\.\*\*\s*(.+)", p.read_text(encoding="utf-8", errors="replace")):
        if int(m.group(1)[1:]) <= 18:
            out[m.group(1)] = m.group(2)
    return out


def check_embed_runtime(a: Audit):
    emb = [f for f in a.files if f.startswith("src/sahi/embed/") and f.endswith(".py")]
    if not emb:
        a.add("INFO", "embed-guard", "src/sahi/embed", 0, "sahi.embed not written yet")
        return
    blob = "\n".join(a.read(f) or "" for f in emb)
    for needle, what in [("BudgetExceeded", "hard budget guard exception"), ("SAHI_ALLOW_API", "explicit API opt-in"),
                         ("api_budget", "persistent budget counter"), ("model_calls", "call log")]:
        if needle not in blob:
            a.add("WARN", "embed-guard", "src/sahi/embed", 0, f"sahi.embed lacks {what} ('{needle}' not found)")
    for scope, label in [("src/sahi/app/", "app server"), ("evaluation/", "evaluation")]:
        fs = [f for f in a.files if f.startswith(scope) and f.endswith(".py")]
        if fs and not any("SAHI_ALLOW_FAKE" in (a.read(f) or "") or "fake" in (a.read(f) or "") for f in fs):
            a.add("WARN", "fake-backend", scope, 0, f"{label} does not visibly refuse the fake backend (SAHI_ALLOW_FAKE)")


def check_readme(a: Audit):
    p = a.root / "README.md"
    if not p.exists():
        return  # layout check reports it
    t = p.read_text(encoding="utf-8", errors="replace")
    sev = "ERROR" if a.final else "WARN"
    if not re.search(r"(?im)^#+.*model[- ]calls?", t):
        a.add(sev, "readme", "README.md", 0, "no 'model calls' section heading (rule: README lists every call to a model)")
    if not re.search(r"(?m)^\s*\|.*\|", t):
        a.add(sev, "readme", "README.md", 0, "no markdown table (model-call table expected)")
    if "/v1/embeddings" not in t:
        a.add(sev, "readme", "README.md", 0, "README never names the /v1/embeddings endpoint")
    if not re.search(r"(?i)param[- ]?2[- ]?embedding", t):
        a.add(sev, "readme", "README.md", 0, "README never names Param 2 Embedding")
    for pat, what in [(r"(?i)how to run|quick ?start|getting started|run (it )?locally|setup", "how to run"),
                      (r"(?i)languages? tested", "languages tested"),
                      (r"(?i)evaluation|results", "results / evaluation"),
                      (r"(?i)credits|acknowledg", "credits"),
                      (r"(?i)bm25|keyword", "keyword-search comparison"),
                      (r"(?i)who (it'?s|is it) for|for whom|users", "who it's for")]:
        if not re.search(pat, t):
            a.add("WARN", "readme", "README.md", 0, f"README section missing: {what}")
    if (a.root / "scripts/local_embed_server.py").exists() and not re.search(r"(?i)open[- ]weights|self[- ]host|local (embedding )?server", t):
        a.add(sev, "readme", "README.md", 0, "local open-weights server exists but README does not disclose it as a model call path")
    if (a.inventory.get("kb_examples_ai_drafted") or a.inventory.get("kb_other_ai_drafted_marks")) \
            and not re.search(r"(?i)ai[- ](drafted|assisted|generated)", t):
        a.add(sev, "readme", "README.md", 0, "knowledge base has AI-drafted content but README does not disclose it")
    for tag in sorted(a.inventory.get("purpose", {})):
        if tag.startswith("<var"):
            continue
        if tag not in t:
            a.add("WARN", "readme", "README.md", 0, f"model-call purpose '{tag}' used in code is not mentioned in README "
                  f"({a.inventory['purpose'][tag][0]})")
    for name, val in a.inventory.get("instruction_constants", {}).items():
        if val and val not in t:
            a.add("WARN", "readme", "README.md", 0, f"instruction text {name}={val!r} not listed in README model-call table")


def check_hf_cache(a: Audit):
    hf = os.environ.get("HF_HOME", "")
    hub = Path(hf) / "hub" if hf else None
    if hub and hub.is_dir():
        models = sorted(d.name for d in hub.iterdir() if d.name.startswith("models--"))
        a.inventory["hf_cache_models"] = models
        for m in models:
            if "param2-embedding" not in m.lower():
                a.add("WARN", "hf-cache", str(hub), 0, f"another model in the HF cache: {m} (must not be used by the product)")
    sp = Path(sys.prefix) / "lib"
    weights = []
    if sp.is_dir():
        for ext in ("*.onnx", "*.safetensors", "*.ftz", "*.gguf", "*.tflite"):
            for f in sp.rglob(ext):
                try:
                    if f.stat().st_size > 1_000_000:
                        weights.append(str(f))
                except OSError:
                    pass
    for w in weights[:20]:
        a.add("WARN", "dep-weights", w, 0, "an installed package ships model weights")


def check_deadline(a: Audit, now: dt.datetime):
    left = DEADLINE - now
    hrs = left.total_seconds() / 3600
    if hrs < 0:
        a.add("ERROR", "deadline", "", 0, "past 21:00 IST 17 Dec: submissions closed (extended deadline)")
    elif hrs < 2:
        a.add("WARN", "deadline", "", 0, f"{hrs:.1f} h to the 21:00 IST deadline: freeze features, submit the form")


# ================================================================= driver
def run(root: Path, final=False, now: dt.datetime | None = None) -> Audit:
    a = Audit(root=root.resolve(), final=final)
    a.files, in_git = list_files(a.root)
    check_layout(a)
    check_gitignore_env(a, in_git)
    check_env_example(a)
    check_secrets(a, in_git)
    for rel in a.files:
        if rel in SELF_FILES or rel.startswith("reviews/") or rel.startswith("docs/"):
            continue
        ext = Path(rel).suffix.lower()
        src = a.read(rel)
        if src is None:
            continue
        raw = src.splitlines()
        if ext in PY_EXT:
            lines = py_code_lines(src)
            check_python(a, rel, src, lines)
            check_code_patterns(a, rel, lines, raw, "py")
        elif ext == ".ipynb":
            code = ipynb_code(src)
            lines = py_code_lines(code)
            check_python(a, rel, code, lines)
            check_code_patterns(a, rel, lines, code.splitlines(), "py")
        elif ext in JS_EXT:
            check_code_patterns(a, rel, js_code_lines(src), raw, "js")
        elif ext in HTML_EXT:
            check_code_patterns(a, rel, html_code_lines(src), raw, "html")
        elif ext in {".sh", ".toml", ".cfg", ".ini"} or Path(rel).name in ("Dockerfile", "Makefile", "Procfile"):
            check_code_patterns(a, rel, [ln.split("#", 1)[0] for ln in raw], raw, "cfg")
        elif ext in {".yaml", ".yml", ".json"} and (rel.startswith("src/") or rel.startswith("deploy/") or rel.startswith("scripts/")):
            check_code_patterns(a, rel, raw, raw, "cfg")
    check_dependency_files(a)
    check_requirements_cover_imports(a)
    check_data(a)
    check_embed_runtime(a)
    check_readme(a)
    check_hf_cache(a)
    check_deadline(a, now or dt.datetime.now(IST))
    return a


def render(a: Audit, now: dt.datetime) -> str:
    order = {"ERROR": 0, "WARN": 1, "INFO": 2}
    fs = sorted(a.findings, key=lambda f: (order[f.severity], f.check, f.path, f.line))
    left = DEADLINE - now
    h, m = divmod(max(0, int(left.total_seconds())) // 60, 60)
    out = [f"Sahi Darwaza rules audit  {now:%Y-%m-%d %H:%M} IST  (deadline 21:00 IST 17 Dec: {h}h{m:02d}m left)",
           f"root: {a.root}   files scanned: {len(a.files)}   mode: {'final' if a.final else 'dev'}", ""]
    for f in fs:
        out.append(f"{f.severity:5} [{f.check}] {f.loc()}  {f.message}")
        if f.hint:
            out.append(f"      -> {f.hint}")
    inv = a.inventory
    out.append("")
    out.append("Inventory (for the README model-call table):")
    out.append(f"  embed() call sites: {len(inv.get('embed_calls', []))}")
    for k in ("purpose", "instruction"):
        for v, locs in sorted(inv.get(k, {}).items()):
            out.append(f"  {k}={v!r}: {', '.join(locs[:4])}{' …' if len(locs) > 4 else ''}")
    for k, v in sorted(inv.get("instruction_constants", {}).items()):
        out.append(f"  constant {k} = {v!r}")
    out.append(f"  KB examples: {inv.get('kb_examples', 0)} (ai-drafted: {inv.get('kb_examples_ai_drafted', 0)}); "
               f"other ai-drafted marks in packs: {inv.get('kb_other_ai_drafted_marks', 0)}")
    if inv.get("dependencies"):
        out.append(f"  dependencies declared: {', '.join(inv['dependencies'])}")
    if inv.get("hf_cache_models"):
        out.append(f"  HF cache models: {', '.join(inv['hf_cache_models'])}")
    if inv.get("py_urls"):
        out.append(f"  external URLs in Python code ({len(inv['py_urls'])}): " + "; ".join(sorted(inv["py_urls"])[:8]))
    n = {s: sum(1 for f in a.findings if f.severity == s) for s in order}
    out.append("")
    out.append(f"SUMMARY: {n['ERROR']} ERROR, {n['WARN']} WARN, {n['INFO']} INFO  =>  {'FAIL' if n['ERROR'] else 'PASS'}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--report", action="store_true", help="always exit 0")
    ap.add_argument("--final", action="store_true", help="pre-submission strictness")
    ap.add_argument("--json", help="also write findings as JSON to this path")
    ap.add_argument("--only", help="comma-separated severities to print (e.g. ERROR,WARN)")
    args = ap.parse_args(argv)
    now = dt.datetime.now(IST)
    try:
        a = run(Path(args.root), final=args.final, now=now)
    except Exception as e:  # never let the auditor silently pass
        print(f"audit_rules: scanner crashed: {e!r}", file=sys.stderr)
        return 0 if args.report else 2
    if args.only:
        keep = {s.strip().upper() for s in args.only.split(",")}
        a.findings = [f for f in a.findings if f.severity in keep] + [f for f in a.findings if f.severity not in keep and False]
    print(render(a, now))
    if args.json:
        inv = {k: (sorted(v) if isinstance(v, set) else v) for k, v in a.inventory.items()}
        Path(args.json).write_text(json.dumps({"time": now.isoformat(), "findings": [asdict(f) for f in a.findings],
                                               "inventory": inv}, ensure_ascii=False, indent=1), encoding="utf-8")
    errors = sum(1 for f in a.findings if f.severity == "ERROR")
    return 0 if (args.report or not errors) else 1


if __name__ == "__main__":
    sys.exit(main())
