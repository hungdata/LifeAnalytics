"""3-Tier Activity Classification & Personalized Active Learning Engine.

Architecture:
- Layer 0 (Priority Override): `FeedbackStore` (`classification_feedback`) user overrides.
- Tier 1 (Deterministic Rule & Regex Engine): Zero-latency domain, application, URL path,
  and unambiguous bilingual (Vietnamese + English) keyword rules with multi-intent deferral.
- Tier 2 (Statistical NLP Pipeline): Scikit-learn `FeatureUnion` (`word` + `char_wb` TF-IDF)
  + `LogisticRegression` with calibrated probability threshold and weighted user-feedback retraining.
- Tier 3 (Semantic Embedding Disambiguator): Pluggable neural embedding interface supporting
  `sentence-transformers` (`paraphrase-multilingual-MiniLM-L12-v2`) cosine similarity against
  bilingual category prototypes, with deterministic concept-vector fallback when neural weights
  are not loaded in memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

VALID_CATEGORIES: Tuple[str, ...] = (
    "Education",
    "Coding",
    "Social Media",
    "Entertainment",
    "Personal",
    "Productivity",
    "Other",
)

# Containers whose app name or root domain can serve vastly different intents
# (e.g., studying algorithms vs. planning a vacation vs. watching entertainment).
MULTI_INTENT_APPS_REGEX = re.compile(
    r"\b(google chrome|chrome|safari|firefox|arc|brave|microsoft edge|edge|opera|"
    r"chatgpt|claude|perplexity)\b",
    re.IGNORECASE,
)

MULTI_INTENT_DOMAINS: frozenset[str] = frozenset(
    {
        "chatgpt.com",
        "chat.openai.com",
        "claude.ai",
        "gemini.google.com",
        "perplexity.ai",
        "youtube.com",
        "m.youtube.com",
        "youtu.be",
        "google.com",
        "bing.com",
    }
)

MULTI_INTENT_TITLE_HINT_REGEX = re.compile(
    r"\b(chatgpt|claude|gemini|youtube)\b",
    re.IGNORECASE,
)


def extract_domain_and_path(url: Optional[str]) -> Tuple[str, str]:
    """Extract normalized lowercase `(domain, path)` from a raw URL or domain string."""
    if not url or not url.strip():
        return "", ""
    raw = url.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower().strip(".")
        if host.startswith("www."):
            host = host[4:]
        path = (parsed.path or "").lower()
        return host, path
    except ValueError:
        return "", ""


def normalize_text(value: Optional[str]) -> str:
    """Collapse whitespace and lowercase text while preserving Vietnamese diacritics."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


@dataclass(frozen=True)
class ClassificationResult:
    """Structured output returned by any tier of `ActivityClassifier`."""

    category: str
    confidence: float
    tier: str
    explanation: str
    probabilities: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "confidence": round(float(self.confidence), 4),
            "tier": self.tier,
            "explanation": self.explanation,
            "probabilities": {
                k: round(float(v), 4) for k, v in self.probabilities.items()
            },
        }


@dataclass(frozen=True)
class FeedbackSample:
    """User-corrected classification sample aligned with `classification_feedback` schema."""

    app: str
    title: str
    url: str
    corrected_category: str
    predicted_category: Optional[str] = None
    apply_to_domain_or_app: bool = False
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def __post_init__(self) -> None:
        if self.corrected_category not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{self.corrected_category}'. "
                f"Expected one of {VALID_CATEGORIES}."
            )


class FeedbackStore:
    """In-memory / serializable personalized override & active-learning sample store."""

    def __init__(self, initial_samples: Optional[Iterable[FeedbackSample]] = None) -> None:
        self._exact_overrides: Dict[Tuple[str, str, str], str] = {}
        self._source_overrides: Dict[Tuple[str, str], str] = {}
        self._samples: List[FeedbackSample] = []
        if initial_samples:
            for sample in initial_samples:
                self.add_feedback(sample)

    @property
    def samples(self) -> List[FeedbackSample]:
        return list(self._samples)

    def add_feedback(self, sample: FeedbackSample) -> None:
        """Register a user correction for priority lookup and future Tier-2 retraining."""
        app_norm = normalize_text(sample.app)
        domain, _ = extract_domain_and_path(sample.url)
        title_norm = normalize_text(sample.title)

        self._exact_overrides[(app_norm, domain, title_norm)] = sample.corrected_category
        if title_norm:
            # Also match same normalized title + domain regardless of browser wrapper
            self._exact_overrides[("", domain, title_norm)] = sample.corrected_category

        if sample.apply_to_domain_or_app and (app_norm or domain):
            if domain not in MULTI_INTENT_DOMAINS:
                self._source_overrides[(app_norm, domain)] = sample.corrected_category

        self._samples.append(sample)

    def lookup(
        self,
        app: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
    ) -> Optional[ClassificationResult]:
        """Return a deterministic user override if one matches `(app, domain, title)`."""
        app_norm = normalize_text(app)
        domain, _ = extract_domain_and_path(url)
        title_norm = normalize_text(title)

        exact_key = (app_norm, domain, title_norm)
        if exact_key in self._exact_overrides:
            cat = self._exact_overrides[exact_key]
            return ClassificationResult(
                category=cat,
                confidence=1.0,
                tier="feedback_override",
                explanation=f"Exact user feedback override for ({app_norm or '*'}, {domain or '*'})",
                probabilities={cat: 1.0},
            )

        domain_title_key = ("", domain, title_norm)
        if title_norm and domain_title_key in self._exact_overrides:
            cat = self._exact_overrides[domain_title_key]
            return ClassificationResult(
                category=cat,
                confidence=1.0,
                tier="feedback_override",
                explanation=f"User title/domain feedback override ({domain or 'any-browser'})",
                probabilities={cat: 1.0},
            )

        source_key = (app_norm, domain)
        if source_key in self._source_overrides:
            cat = self._source_overrides[source_key]
            return ClassificationResult(
                category=cat,
                confidence=0.99,
                tier="feedback_override",
                explanation=f"User source-level override for ({app_norm or '*'}, {domain or '*'})",
                probabilities={cat: 0.99},
            )

        return None


@dataclass(frozen=True)
class _CompiledRule:
    name: str
    category: str
    confidence: float
    field_target: str  # "app", "domain", "url_path", "title"
    pattern: re.Pattern[str]


class RuleBasedMatcher:
    """Tier 1 deterministic regex & domain/app matcher (<0.1ms per event)."""

    def __init__(self) -> None:
        self._domain_map: Dict[str, Tuple[str, float]] = {
            # Education
            "coursera.org": ("Education", 0.98),
            "edx.org": ("Education", 0.98),
            "udemy.com": ("Education", 0.97),
            "khanacademy.org": ("Education", 0.98),
            "scholar.google.com": ("Education", 0.98),
            "arxiv.org": ("Education", 0.98),
            "overleaf.com": ("Education", 0.97),
            "ankiweb.net": ("Education", 0.97),
            "quizlet.com": ("Education", 0.96),
            "duolingo.com": ("Education", 0.96),
            "fullstack.edu.vn": ("Education", 0.96),
            "viblo.asia": ("Education", 0.94),
            "kafka.apache.org": ("Education", 0.95),
            "docs.python.org": ("Education", 0.96),
            "pytorch.org": ("Education", 0.95),
            "scikit-learn.org": ("Education", 0.96),
            # Coding
            "github.com": ("Coding", 0.97),
            "gitlab.com": ("Coding", 0.97),
            "bitbucket.org": ("Coding", 0.96),
            "leetcode.com": ("Coding", 0.98),
            "hackerrank.com": ("Coding", 0.98),
            "codeforces.com": ("Coding", 0.98),
            "stackoverflow.com": ("Coding", 0.95),
            "pypi.org": ("Coding", 0.94),
            "npmjs.com": ("Coding", 0.94),
            "hub.docker.com": ("Coding", 0.95),
            "localhost": ("Coding", 0.93),
            "127.0.0.1": ("Coding", 0.93),
            # Social Media
            "facebook.com": ("Social Media", 0.98),
            "m.facebook.com": ("Social Media", 0.98),
            "messenger.com": ("Social Media", 0.95),
            "instagram.com": ("Social Media", 0.98),
            "tiktok.com": ("Social Media", 0.98),
            "threads.net": ("Social Media", 0.98),
            "x.com": ("Social Media", 0.96),
            "twitter.com": ("Social Media", 0.96),
            "chat.zalo.me": ("Social Media", 0.94),
            "zalo.me": ("Social Media", 0.94),
            "reddit.com": ("Social Media", 0.90),
            # Entertainment
            "netflix.com": ("Entertainment", 0.98),
            "twitch.tv": ("Entertainment", 0.97),
            "open.spotify.com": ("Entertainment", 0.95),
            "spotify.com": ("Entertainment", 0.95),
            "soundcloud.com": ("Entertainment", 0.94),
            "zingmp3.vn": ("Entertainment", 0.96),
            "vieon.vn": ("Entertainment", 0.97),
            "fptplay.vn": ("Entertainment", 0.97),
            "store.steampowered.com": ("Entertainment", 0.97),
            "roblox.com": ("Entertainment", 0.98),
            # Productivity
            "notion.so": ("Productivity", 0.95),
            "calendar.google.com": ("Productivity", 0.96),
            "docs.google.com": ("Productivity", 0.93),
            "sheets.google.com": ("Productivity", 0.94),
            "slides.google.com": ("Productivity", 0.93),
            "mail.google.com": ("Productivity", 0.92),
            "trello.com": ("Productivity", 0.95),
            "linear.app": ("Productivity", 0.95),
            "figma.com": ("Productivity", 0.93),
        }

        self._rules: List[_CompiledRule] = [
            # Dedicated Coding IDEs, terminals & devtools
            _CompiledRule(
                name="app_coding_ide",
                category="Coding",
                confidence=0.98,
                field_target="app",
                pattern=re.compile(
                    r"^("
                    r"vs\s*code|visual studio code|code|cursor|pycharm|intellij.*|"
                    r"webstorm|goland|clion|android studio|xcode|datagrip|neovim|vim|"
                    r"sublime text|iterm2?|terminal|warp|alacritty|kitty|"
                    r"docker desktop|postman|insomnia|dbeaver|tableplus|github desktop"
                    r")$",
                    re.IGNORECASE,
                ),
            ),
            # Dedicated Education desktop/mobile apps
            _CompiledRule(
                name="app_education",
                category="Education",
                confidence=0.96,
                field_target="app",
                pattern=re.compile(
                    r"^(anki|zotero|mendeley|coursera|duolingo|khan academy|udemy)$",
                    re.IGNORECASE,
                ),
            ),
            # Dedicated Social Media apps
            _CompiledRule(
                name="app_social_media",
                category="Social Media",
                confidence=0.97,
                field_target="app",
                pattern=re.compile(
                    r"^(facebook|messenger|instagram|tiktok|threads|twitter|x|zalo|snapchat|bereal)$",
                    re.IGNORECASE,
                ),
            ),
            # Dedicated Entertainment apps
            _CompiledRule(
                name="app_entertainment",
                category="Entertainment",
                confidence=0.97,
                field_target="app",
                pattern=re.compile(
                    r"^(netflix|spotify|steam|league of legends|valorant|genshin impact|"
                    r"roblox|twitch|apple music|vlc)$",
                    re.IGNORECASE,
                ),
            ),
            # Dedicated Productivity apps
            _CompiledRule(
                name="app_productivity",
                category="Productivity",
                confidence=0.94,
                field_target="app",
                pattern=re.compile(
                    r"^(notion|obsidian|todoist|things|microsoft word|microsoft excel|"
                    r"microsoft powerpoint|google calendar|calendar|slack|microsoft teams|jira|linear|figma)$",
                    re.IGNORECASE,
                ),
            ),
            # URL Path high-precision rules (even on multi-intent hosts like YouTube Shorts)
            _CompiledRule(
                name="url_youtube_shorts",
                category="Entertainment",
                confidence=0.94,
                field_target="url_path",
                pattern=re.compile(r"^/shorts(/|$)", re.IGNORECASE),
            ),
            _CompiledRule(
                name="url_docs_subdomain_or_path",
                category="Education",
                confidence=0.93,
                field_target="url_path",
                pattern=re.compile(r"/(docs?|documentation|reference|tutorial|guide|courses?)(/|$)", re.IGNORECASE),
            ),
            # Title high-precision rules (applied ONLY when NOT inside ambiguous AI/video multi-intent container)
            _CompiledRule(
                name="title_documentation_or_course",
                category="Education",
                confidence=0.92,
                field_target="title",
                pattern=re.compile(
                    r"(\bdocumentation\b|\bapi\s+reference\b|\bcourse\b|\blecture\s*\d*\b|"
                    r"\bsyllabus\b|\barxiv\b|\bgiáo\s+trình\b|\bbài\s+giảng\b|\bôn\s+thi\b|"
                    r"\bđề\s+cương\b|\bluận\s+văn\b|\bkhóa\s+học\b)",
                    re.IGNORECASE,
                ),
            ),
            _CompiledRule(
                name="title_source_code_or_debug",
                category="Coding",
                confidence=0.91,
                field_target="title",
                pattern=re.compile(
                    r"(\b[a-zA-Z0-9_\-]+\.(py|ipynb|js|ts|tsx|jsx|kt|java|go|rs|cpp|sql|yaml|dockerfile)\b|"
                    r"\bpull\s+request\b|\bgit\s+commit\b|\bstack\s*overflow\b|\bleetcode\b)",
                    re.IGNORECASE,
                ),
            ),
            _CompiledRule(
                name="title_social_media_explicit",
                category="Social Media",
                confidence=0.93,
                field_target="title",
                pattern=re.compile(
                    r"(\bfacebook\b|\btiktok\b|\binstagram\b|\bthreads\b|\bnews\s*feed\b)",
                    re.IGNORECASE,
                ),
            ),
        ]

    def is_multi_intent_context(
        self, app: str, domain: str, title: str
    ) -> bool:
        """Detect multi-intent wrappers (ChatGPT, Claude, Gemini, YouTube) needing NLP/Embeddings."""
        if domain in MULTI_INTENT_DOMAINS:
            return True
        if re.search(r"\b(chatgpt|claude|gemini)\b", app, re.IGNORECASE):
            return True
        if MULTI_INTENT_TITLE_HINT_REGEX.search(title):
            return True
        return False

    def match(
        self,
        app: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
    ) -> Optional[ClassificationResult]:
        """Attempt high-precision deterministic classification; return `None` if ambiguous."""
        app_clean = (app or "").strip()
        title_clean = (title or "").strip()
        domain, url_path = extract_domain_and_path(url)

        # 1. Exact or suffix domain lookup (excluding multi-intent domains)
        if domain and domain not in MULTI_INTENT_DOMAINS:
            if domain in self._domain_map:
                cat, conf = self._domain_map[domain]
                return ClassificationResult(
                    category=cat,
                    confidence=conf,
                    tier="tier1_rule",
                    explanation=f"domain_exact:{domain}",
                    probabilities={cat: conf},
                )
            # Check parent domain suffix (e.g. docs.kafka.apache.org -> kafka.apache.org, or docs.*)
            if domain.startswith("docs.") or domain.endswith(".readthedocs.io"):
                return ClassificationResult(
                    category="Education",
                    confidence=0.94,
                    tier="tier1_rule",
                    explanation=f"domain_docs_pattern:{domain}",
                    probabilities={"Education": 0.94},
                )
            for registered_domain, (cat, conf) in self._domain_map.items():
                if domain.endswith("." + registered_domain):
                    return ClassificationResult(
                        category=cat,
                        confidence=conf,
                        tier="tier1_rule",
                        explanation=f"domain_suffix:{registered_domain}",
                        probabilities={cat: conf},
                    )

        # 2. Dedicated single-purpose desktop/mobile application rules
        for rule in self._rules:
            if rule.field_target == "app" and app_clean:
                if rule.pattern.search(app_clean):
                    return ClassificationResult(
                        category=rule.category,
                        confidence=rule.confidence,
                        tier="tier1_rule",
                        explanation=f"rule:{rule.name}",
                        probabilities={rule.category: rule.confidence},
                    )

        # 3. High-precision URL path rules (e.g., /shorts on YouTube or /documentation)
        for rule in self._rules:
            if rule.field_target == "url_path" and url_path:
                if rule.pattern.search(url_path):
                    return ClassificationResult(
                        category=rule.category,
                        confidence=rule.confidence,
                        tier="tier1_rule",
                        explanation=f"rule:{rule.name}",
                        probabilities={rule.category: rule.confidence},
                    )

        # 4. If inside a multi-intent AI/video context (e.g. ChatGPT, Claude, YouTube watch),
        # defer to Tier 2 / Tier 3 semantic disambiguation rather than firing brittle keyword rules.
        if self.is_multi_intent_context(app_clean, domain, title_clean):
            return None

        # 5. Unambiguous title regexes for standard browser/desktop windows
        for rule in self._rules:
            if rule.field_target == "title" and title_clean:
                if rule.pattern.search(title_clean):
                    return ClassificationResult(
                        category=rule.category,
                        confidence=rule.confidence,
                        tier="tier1_rule",
                        explanation=f"rule:{rule.name}",
                        probabilities={rule.category: rule.confidence},
                    )

        return None


# Canonical generic bilingual activity descriptors for Day-0 Cold-Start initialization.
# Contains strictly generic activity phrases (zero personal or user records).
DEFAULT_BILINGUAL_SEED_CORPUS: Tuple[Tuple[str, str], ...] = (
    # Education
    ("bài giảng giải tích tuyến tính và đại số ma trận", "Education"),
    ("ôn tập xác suất thống kê và kiểm định giả thuyết", "Education"),
    ("giải thích thuật toán quy hoạch động và đồ thị", "Education"),
    ("học máy machine learning lecture neural networks deep learning", "Education"),
    ("đọc tài liệu nghiên cứu khoa học computer science paper", "Education"),
    ("tự học tiếng anh ielts reading listening vocabulary", "Education"),
    ("khóa học cấu trúc dữ liệu và giải thuật cơ bản", "Education"),
    ("distributed systems documentation consensus raft kafka", "Education"),
    ("hướng dẫn chứng minh định lý toán rời rạc", "Education"),
    ("ôn thi cuối kỳ môn hệ điều hành và mạng máy tính", "Education"),
    # Coding
    ("viết code python backend fastapi sqlalchemy postgresql", "Coding"),
    ("sửa lỗi bug unit test pytest integration pipeline", "Coding"),
    ("implement binary search tree algorithm in python typescript", "Coding"),
    ("debug docker compose container networking kubernetes", "Coding"),
    ("review pull request git merge conflict refactoring", "Coding"),
    ("lập trình ứng dụng di động flutter kotlin android", "Coding"),
    ("viết truy vấn sql tối ưu index bảng dữ liệu", "Coding"),
    ("xây dựng data pipeline apache airflow kafka spark", "Coding"),
    ("thiết kế rest api authentication jwt middleware", "Coding"),
    ("chạy script huấn luyện mô hình scikit-learn numpy", "Coding"),
    # Social Media
    ("lướt bảng tin mạng xã hội xem ảnh bạn bè", "Social Media"),
    ("nhắn tin trò chuyện nhóm chat bình luận bài đăng", "Social Media"),
    ("xem story reels ngắn cập nhật trạng thái cá nhân", "Social Media"),
    ("scrolling social feed trending posts comments", "Social Media"),
    ("trò chuyện tin nhắn cộng đồng fanpage hội nhóm", "Social Media"),
    ("đăng bài chia sẻ khoảnh khắc tương tác mạng xã hội", "Social Media"),
    ("social network notifications messages timeline", "Social Media"),
    ("xem bình luận tranh luận xu hướng mạng xã hội", "Social Media"),
    # Entertainment
    ("xem phim điện ảnh hành động tập mới vietsub", "Entertainment"),
    ("nghe nhạc thư giãn playlist lofi pop ballad", "Entertainment"),
    ("chơi game giải trí đấu xếp hạng cùng đồng đội", "Entertainment"),
    ("xem livestream bình luận bóng đá thể thao cuối tuần", "Entertainment"),
    ("xem video hài kịch show truyền hình thực tế anime", "Entertainment"),
    ("watch movie series episode trailer streaming hd", "Entertainment"),
    ("gaming tournament highlight gameplay esports stream", "Entertainment"),
    ("nghe podcast giải trí kể chuyện đêm khuya", "Entertainment"),
    # Personal
    ("lên kế hoạch du lịch lịch trình nghỉ dưỡng đặt phòng khách sạn", "Personal"),
    ("tìm hiểu địa điểm ăn uống du lịch tự túc cuối tuần", "Personal"),
    ("quản lý chi tiêu cá nhân ngân sách tiết kiệm gia đình", "Personal"),
    ("mua sắm đồ gia dụng quần áo thương mại điện tử", "Personal"),
    ("theo dõi chế độ dinh dưỡng tập thể dục sức khỏe giấc ngủ", "Personal"),
    ("viết nhật ký cá nhân suy ngẫm mục tiêu cuộc sống", "Personal"),
    ("planning vacation itinerary flights hotel booking personal trip", "Personal"),
    ("công thức nấu ăn bữa tối chăm sóc nhà cửa", "Personal"),
    # Productivity
    ("quản lý danh sách công việc kế hoạch tuần lịch họp", "Productivity"),
    ("soạn thảo email công việc báo cáo tiến độ dự án", "Productivity"),
    ("ghi chú biên bản cuộc họp phân công nhiệm vụ nhóm", "Productivity"),
    ("sắp xếp lịch trình google calendar deadline công việc", "Productivity"),
    ("chuẩn bị slide thuyết trình báo cáo tổng kết quý", "Productivity"),
    ("project management sprint planning roadmap task board", "Productivity"),
    ("tổng hợp bảng tính kế hoạch vận hành tài liệu văn phòng", "Productivity"),
    ("weekly review todo checklist workspace organization", "Productivity"),
    # Other
    ("cài đặt hệ thống cập nhật phần mềm điều chỉnh màn hình", "Other"),
    ("quản lý thư mục tệp tin giải nén dung lượng ổ cứng", "Other"),
    ("màn hình chờ đăng nhập kiểm tra kết nối wifi mạng", "Other"),
    ("system preferences settings file manager control panel", "Other"),
    ("new tab blank page untitled window", "Other"),
    ("kiểm tra thông tin pin cấu hình thiết bị", "Other"),
)


def _compose_feature_text(
    app: Optional[str], title: Optional[str], url: Optional[str]
) -> str:
    """Build normalized feature string removing multi-intent wrapper noise when appropriate."""
    app_norm = normalize_text(app)
    domain, path = extract_domain_and_path(url)
    title_norm = normalize_text(title)

    # Strip generic browser/assistant prefixes so downstream TF-IDF/Embeddings focus on user intent
    cleaned_title = re.sub(
        r"\b(google chrome|mozilla firefox|safari|microsoft edge|chatgpt|claude|youtube)\b",
        " ",
        title_norm,
        flags=re.IGNORECASE,
    )
    cleaned_title = re.sub(r"[-|–—:]+", " ", cleaned_title)
    cleaned_title = re.sub(r"\s+", " ", cleaned_title).strip()

    parts: List[str] = []
    if app_norm and not MULTI_INTENT_APPS_REGEX.search(app_norm):
        parts.append(app_norm)
    if domain and domain not in MULTI_INTENT_DOMAINS:
        parts.append(domain.replace(".", " "))
    if path and path not in ("/", ""):
        parts.append(path.replace("/", " ").replace("-", " ").replace("_", " "))
    if cleaned_title:
        parts.append(cleaned_title)
    elif title_norm:
        parts.append(title_norm)

    return " ".join(parts).strip()


class TfidfLinearClassifier:
    """Tier 2 Scikit-learn Word+Char TF-IDF + LogisticRegression classifier."""

    def __init__(
        self,
        confidence_threshold: float = 0.62,
        seed_corpus: Sequence[Tuple[str, str]] = DEFAULT_BILINGUAL_SEED_CORPUS,
    ) -> None:
        self.confidence_threshold = float(confidence_threshold)
        self._base_corpus: List[Tuple[str, str]] = list(seed_corpus)
        self._pipeline: Pipeline = self._build_pipeline()
        self._is_fitted: bool = False
        if self._base_corpus:
            self._fit_internal(self._base_corpus, feedback_samples=[])

    @staticmethod
    def _build_pipeline() -> Pipeline:
        features = FeatureUnion(
            transformer_list=[
                (
                    "word_tfidf",
                    TfidfVectorizer(
                        ngram_range=(1, 2),
                        lowercase=True,
                        sublinear_tf=True,
                        token_pattern=r"(?u)\b\w+\b",
                    ),
                ),
                (
                    "char_tfidf",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(3, 5),
                        lowercase=True,
                        sublinear_tf=True,
                    ),
                ),
            ]
        )
        clf = LogisticRegression(
            C=2.5,
            max_iter=1000,
            class_weight="balanced",
            random_state=42,
        )
        return Pipeline([("features", features), ("clf", clf)])

    def _fit_internal(
        self,
        base_samples: Sequence[Tuple[str, str]],
        feedback_samples: Sequence[FeedbackSample],
        feedback_weight: float = 3.5,
    ) -> None:
        texts: List[str] = []
        labels: List[str] = []
        weights: List[float] = []

        for text, label in base_samples:
            if text.strip() and label in VALID_CATEGORIES:
                texts.append(normalize_text(text))
                labels.append(label)
                weights.append(1.0)

        for fb in feedback_samples:
            feat_text = _compose_feature_text(fb.app, fb.title, fb.url)
            if feat_text and fb.corrected_category in VALID_CATEGORIES:
                texts.append(feat_text)
                labels.append(fb.corrected_category)
                weights.append(float(feedback_weight))

        if len(set(labels)) >= 2:
            self._pipeline.fit(
                texts,
                labels,
                clf__sample_weight=np.asarray(weights, dtype=np.float64),
            )
            self._is_fitted = True

    def fit(
        self,
        labeled_texts: Sequence[Tuple[str, str]],
        keep_seed_corpus: bool = True,
    ) -> None:
        """Fit or update the TF-IDF + LogisticRegression model with labeled `(text, category)` pairs."""
        combined = list(self._base_corpus) if keep_seed_corpus else []
        combined.extend(labeled_texts)
        self._base_corpus = combined
        self._fit_internal(self._base_corpus, feedback_samples=[])

    def retrain_with_feedback(
        self,
        feedback_samples: Sequence[FeedbackSample],
        feedback_weight: float = 3.5,
    ) -> None:
        """Incrementally re-fit Tier 2 combining seed taxonomy and up-weighted user feedback."""
        self._fit_internal(
            self._base_corpus,
            feedback_samples=feedback_samples,
            feedback_weight=feedback_weight,
        )

    def predict(
        self,
        app: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
    ) -> ClassificationResult:
        """Predict category probabilities with Tier 2 TF-IDF + LogisticRegression."""
        feat_text = _compose_feature_text(app, title, url)
        if not self._is_fitted or not feat_text:
            return ClassificationResult(
                category="Other",
                confidence=0.0,
                tier="tier2_tfidf_lr",
                explanation="empty_or_unfitted_feature_text",
                probabilities={},
            )

        proba_vec = self._pipeline.predict_proba([feat_text])[0]
        classes: Sequence[str] = list(self._pipeline.classes_)
        prob_map = {cls: float(prob) for cls, prob in zip(classes, proba_vec)}
        best_idx = int(np.argmax(proba_vec))
        best_cat = classes[best_idx]
        best_conf = float(proba_vec[best_idx])

        return ClassificationResult(
            category=best_cat,
            confidence=best_conf,
            tier="tier2_tfidf_lr",
            explanation=f"tfidf_logreg(top='{best_cat}', conf={best_conf:.3f})",
            probabilities=prob_map,
        )


# Bilingual semantic prototype anchors for Tier 3 cosine-similarity disambiguation.
CATEGORY_PROTOTYPES: Dict[str, Tuple[str, ...]] = {
    "Education": (
        "giải thích thuật toán cấu trúc dữ liệu lý thuyết khoa học máy tính bài giảng giáo trình ôn thi đại học",
        "học máy trí tuệ nhân tạo toán giải tích đại số tuyến tính xác suất thống kê nghiên cứu khoa học luận văn",
        "học ngoại ngữ từ vựng ngữ pháp khóa học trực tuyến đọc tài liệu học thuật chứng minh định lý",
        "explain algorithm data structures computer science lecture tutorial course academic research paper exam study",
    ),
    "Coding": (
        "viết mã nguồn lập trình phần mềm sửa lỗi bug debug kiểm thử phần mềm unit test git pull request",
        "phát triển backend frontend cơ sở dữ liệu sql docker kubernetes triển khai hệ thống api microservice",
        "software engineering coding python typescript kotlin sql terminal debugging ide repository deployment",
    ),
    "Social Media": (
        "mạng xã hội lướt bảng tin xem trạng thái bình luận nhắn tin trò chuyện bạn bè đăng ảnh chia sẻ story",
        "tương tác cộng đồng hội nhóm xu hướng mạng tin nhắn cá nhân thông báo mạng xã hội",
        "social media newsfeed scrolling chatting messaging friends comments posts reels timeline",
    ),
    "Entertainment": (
        "xem phim điện ảnh hoạt hình anime nghe nhạc thư giãn chơi game giải trí thể thao điện tử",
        "xem livestream bóng đá hài kịch chương trình giải trí cuối tuần nghe nhạc trực tuyến",
        "watch movies streaming series music playlist gaming esports entertainment comedy show",
    ),
    "Personal": (
        "lên kế hoạch du lịch lịch trình nghỉ dưỡng đặt vé máy bay khách sạn địa điểm tham quan ăn uống",
        "quản lý tài chính chi tiêu cá nhân mua sắm gia đình chăm sóc sức khỏe dinh dưỡng tập thể dục nhật ký",
        "plan travel trip itinerary vacation booking personal finance shopping health lifestyle family journal",
    ),
    "Productivity": (
        "quản lý công việc dự án lịch họp tuần ghi chú biên bản soạn email báo cáo tiến độ công sở",
        "lập kế hoạch làm việc phân công nhiệm vụ bảng tiến độ tài liệu văn phòng thuyết trình",
        "task management calendar schedule meeting notes office email project roadmap productivity workflow",
    ),
    "Other": (
        "cài đặt hệ thống quản lý tệp tin cấu hình thiết bị màn hình chờ kết nối mạng",
        "system settings file explorer desktop idle configuration utility",
    ),
}


class SemanticEmbeddingClassifier:
    """Tier 3 Pluggable Semantic Embedding Classifier with offline prototype fallback.

    Supports:
    1. Pluggable `embedding_fn(texts: Sequence[str]) -> np.ndarray` (e.g., wrapping
       `SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2').encode`).
    2. Optional lazy initialization of `sentence_transformers` when `load_neural_model=True`.
    3. Clean, zero-network deterministic multilingual concept-subspace fallback when neural
       weights are not loaded, preserving cosine similarity prototype geometry.
    """

    DEFAULT_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

    def __init__(
        self,
        embedding_fn: Optional[Callable[[Sequence[str]], np.ndarray]] = None,
        model_name: str = DEFAULT_MODEL_NAME,
        load_neural_model: bool = False,
        prototypes: Optional[Dict[str, Tuple[str, ...]]] = None,
        min_similarity_threshold: float = 0.08,
        softmax_temperature: float = 0.12,
    ) -> None:
        self.model_name = model_name
        self.min_similarity_threshold = float(min_similarity_threshold)
        self.softmax_temperature = float(softmax_temperature)
        self._prototypes = prototypes or CATEGORY_PROTOTYPES
        self._embedding_fn: Optional[Callable[[Sequence[str]], np.ndarray]] = embedding_fn
        self._backend_name: str = "custom_embedding_fn" if embedding_fn is not None else "concept_subspace_fallback"

        if self._embedding_fn is None and load_neural_model:
            self.try_load_sentence_transformer(model_name)

        # Build offline multilingual concept vectorizer for fallback when neural weights aren't loaded
        self._fallback_vectorizer = FeatureUnion(
            transformer_list=[
                (
                    "word",
                    TfidfVectorizer(
                        ngram_range=(1, 2),
                        lowercase=True,
                        sublinear_tf=True,
                        token_pattern=r"(?u)\b\w+\b",
                    ),
                ),
                (
                    "char",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(3, 5),
                        lowercase=True,
                        sublinear_tf=True,
                    ),
                ),
            ]
        )
        all_proto_texts: List[str] = []
        for phrases in self._prototypes.values():
            all_proto_texts.extend(normalize_text(p) for p in phrases)
        for seed_text, _ in DEFAULT_BILINGUAL_SEED_CORPUS:
            all_proto_texts.append(normalize_text(seed_text))
        self._fallback_vectorizer.fit(all_proto_texts)

        self._category_order: List[str] = [
            cat for cat in VALID_CATEGORIES if cat in self._prototypes
        ]
        self._prototype_centroids: np.ndarray = self._compute_prototype_centroids()

    @property
    def backend_name(self) -> str:
        return self._backend_name

    def try_load_sentence_transformer(self, model_name: Optional[str] = None) -> bool:
        """Attempt to load `sentence-transformers` model; cleanly retain fallback on failure."""
        target_model = model_name or self.model_name
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

            st_model = SentenceTransformer(target_model)

            def _st_encode(texts: Sequence[str]) -> np.ndarray:
                arr = st_model.encode(
                    list(texts),
                    convert_to_numpy=True,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
                return np.asarray(arr, dtype=np.float64)

            self._embedding_fn = _st_encode
            self._backend_name = f"sentence_transformers:{target_model}"
            self._prototype_centroids = self._compute_prototype_centroids()
            return True
        except Exception:
            self._backend_name = "concept_subspace_fallback"
            return False

    def _encode_texts(self, texts: Sequence[str]) -> np.ndarray:
        cleaned = [normalize_text(t) or "empty" for t in texts]
        if self._embedding_fn is not None:
            vecs = np.asarray(self._embedding_fn(cleaned), dtype=np.float64)
        else:
            sparse_mat = self._fallback_vectorizer.transform(cleaned)
            vecs = sparse_mat.toarray().astype(np.float64)

        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        return vecs / norms

    def _compute_prototype_centroids(self) -> np.ndarray:
        centroids: List[np.ndarray] = []
        for cat in self._category_order:
            phrases = self._prototypes[cat]
            emb = self._encode_texts(phrases)
            mean_vec = np.mean(emb, axis=0)
            norm = float(np.linalg.norm(mean_vec))
            if norm > 1e-12:
                mean_vec = mean_vec / norm
            centroids.append(mean_vec)
        return np.vstack(centroids)

    def classify(
        self,
        app: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
    ) -> ClassificationResult:
        """Classify activity via cosine similarity against L2-normalized category prototypes."""
        feat_text = _compose_feature_text(app, title, url)
        if not feat_text:
            return ClassificationResult(
                category="Other",
                confidence=0.5,
                tier="fallback_other",
                explanation="empty_activity_context",
                probabilities={"Other": 1.0},
            )

        query_vec = self._encode_texts([feat_text])[0]
        similarities = self._prototype_centroids @ query_vec  # shape: (n_categories,)

        best_idx = int(np.argmax(similarities))
        best_sim = float(similarities[best_idx])
        best_cat = self._category_order[best_idx]

        # Temperature-scaled softmax over cosine similarities for calibrated probability output
        scaled = (similarities - np.max(similarities)) / max(1e-4, self.softmax_temperature)
        exp_scores = np.exp(scaled)
        probs = exp_scores / np.sum(exp_scores)
        prob_map = {
            cat: float(prob) for cat, prob in zip(self._category_order, probs)
        }

        if best_sim < self.min_similarity_threshold:
            return ClassificationResult(
                category="Other",
                confidence=max(0.35, float(prob_map.get("Other", 0.35))),
                tier="fallback_other",
                explanation=f"low_semantic_similarity({best_sim:.3f}<{self.min_similarity_threshold:.3f})",
                probabilities=prob_map,
            )

        confidence = float(min(0.99, max(prob_map[best_cat], best_sim)))
        return ClassificationResult(
            category=best_cat,
            confidence=confidence,
            tier="tier3_embedding",
            explanation=f"{self._backend_name}:cos_sim={best_sim:.3f}",
            probabilities=prob_map,
        )


class ActivityClassifier:
    """Unified 3-Tier Activity Classifier + Personalized Active Learning Feedback Engine."""

    def __init__(
        self,
        feedback_store: Optional[FeedbackStore] = None,
        tier1_matcher: Optional[RuleBasedMatcher] = None,
        tier2_classifier: Optional[TfidfLinearClassifier] = None,
        tier3_classifier: Optional[SemanticEmbeddingClassifier] = None,
        tier2_confidence_threshold: float = 0.62,
        multi_intent_tier2_threshold: float = 0.78,
    ) -> None:
        self.feedback_store = feedback_store or FeedbackStore()
        self.tier1 = tier1_matcher or RuleBasedMatcher()
        self.tier2 = tier2_classifier or TfidfLinearClassifier(
            confidence_threshold=tier2_confidence_threshold
        )
        self.tier3 = tier3_classifier or SemanticEmbeddingClassifier()
        self.tier2_confidence_threshold = float(tier2_confidence_threshold)
        self.multi_intent_tier2_threshold = float(multi_intent_tier2_threshold)

        if self.feedback_store.samples:
            self.tier2.retrain_with_feedback(self.feedback_store.samples)

    def classify(
        self,
        app: Optional[str] = None,
        title: Optional[str] = None,
        url: Optional[str] = None,
    ) -> ClassificationResult:
        """Classify a single normalized activity event across Feedback -> Tier 1 -> Tier 2 -> Tier 3."""
        # Layer 0: Personalized User Feedback Override (`classification_feedback`)
        override = self.feedback_store.lookup(app=app, title=title, url=url)
        if override is not None:
            return override

        # Tier 1: Deterministic Rule & Regex Matcher
        t1_res = self.tier1.match(app=app, title=title, url=url)
        if t1_res is not None:
            return t1_res

        # Determine if this is a multi-intent container (e.g. ChatGPT, Claude, YouTube)
        domain, _ = extract_domain_and_path(url)
        is_multi_intent = self.tier1.is_multi_intent_context(
            app or "", domain, title or ""
        )
        effective_t2_threshold = (
            self.multi_intent_tier2_threshold
            if is_multi_intent
            else self.tier2_confidence_threshold
        )

        # Tier 2: Word + Char TF-IDF + LogisticRegression
        t2_res = self.tier2.predict(app=app, title=title, url=url)
        if t2_res.confidence >= effective_t2_threshold:
            return t2_res

        # Tier 3: Semantic Embedding Cosine Similarity against Bilingual Category Prototypes
        t3_res = self.tier3.classify(app=app, title=title, url=url)
        if t3_res.tier == "tier3_embedding":
            return t3_res

        # Graceful fallback if both Tier 2 and Tier 3 have weak signal
        if t2_res.confidence >= 0.40 and math.isfinite(t2_res.confidence):
            return t2_res
        return t3_res

    def classify_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """Enrich a normalized ActivityWatch/Mobile event dict with classification fields."""
        result = self.classify(
            app=event.get("app"),
            title=event.get("title"),
            url=event.get("url"),
        )
        enriched = dict(event)
        enriched["category"] = result.category
        enriched["classification_confidence"] = round(result.confidence, 4)
        enriched["classification_tier"] = result.tier
        enriched["classification_explanation"] = result.explanation
        return enriched

    def record_feedback(
        self,
        app: str,
        title: str,
        url: str,
        corrected_category: str,
        predicted_category: Optional[str] = None,
        apply_to_domain_or_app: bool = False,
        retrain_tier2: bool = True,
    ) -> FeedbackSample:
        """Store user feedback override and optionally trigger immediate Tier 2 retraining."""
        sample = FeedbackSample(
            app=app,
            title=title,
            url=url,
            corrected_category=corrected_category,
            predicted_category=predicted_category,
            apply_to_domain_or_app=apply_to_domain_or_app,
        )
        self.feedback_store.add_feedback(sample)
        if retrain_tier2:
            self.tier2.retrain_with_feedback(self.feedback_store.samples)
        return sample
