import hashlib
import re
from datetime import datetime, timedelta

from rapidfuzz.distance import JaroWinkler
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.core.text import fold
from jobwatch.db.models import JobChange, JobPosting

# Katlanmış şirket adından yasal ekler ayıklanır ("a.ş." -> "a s", "anonim şirketi").
_LEGAL_SUFFIX_RE = re.compile(r"(?<!\w)(t\s+)?a\s*s(?!\w)|(?<!\w)anonim sirketi(?!\w)|(?<!\w)(ltd|sti|limited)(?!\w)")
_WS_RE = re.compile(r"\s+")

JARO_WINKLER_THRESHOLD = 0.92


def canonical_company(name: str) -> str:
    folded = fold(name)
    folded = _LEGAL_SUFFIX_RE.sub(" ", folded)
    return _WS_RE.sub(" ", folded).strip()


def make_cross_key(company: str, title_norm: str, city_norm: str) -> str:
    raw = "|".join([canonical_company(company), title_norm, city_norm])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def title_similarity(title_norm_a: str, title_norm_b: str) -> float:
    return JaroWinkler.normalized_similarity(title_norm_a, title_norm_b)


SIMHASH_MAX_DISTANCE = 3
# Açıklaması olmayan (toplayıcı) ilanda yalnızca başlıkla karar verilir; eşik daha sıkı.
TITLE_ONLY_THRESHOLD = 0.96


def simhash64(description_norm: str | None) -> str | None:
    tokens = (description_norm or "").split()
    if len(tokens) < 20:
        return None
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        from simhash import Simhash
    return f"{Simhash(tokens).value:016x}"


def hamming(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


# Aynı gruptaki (şirket + başlık + şehir) son window_days gün içinde, önceki günlerde yayınlanmış kayıtlar (kapanmış ya
# da hâlâ açık) ve ilanın kaldırılıp yeniden açılması tekrar sayılır; aynı gün açılan aynı başlıklı ilanlar ayrı pozisyondur.
def repost_counts(
    items: list[tuple[int, str, datetime]], window_days: int, reopened: dict[int, int] | None = None,
) -> dict[int, tuple[int, list[datetime]]]:
    groups: dict[str, list[tuple[int, datetime]]] = {}
    for posting_id, key, moment in items:
        groups.setdefault(key, []).append((posting_id, moment))
    result = {}
    for members in groups.values():
        for posting_id, moment in members:
            earlier = sorted(m for other, m in members if other != posting_id and m.date() < moment.date()
                             and moment - m <= timedelta(days=window_days))
            result[posting_id] = (len(earlier) + (reopened or {}).get(posting_id, 0), earlier)
    return result



def repost_info(session: Session) -> dict[int, tuple[int, list[datetime]]]:
    rows = session.execute(select(
        JobPosting.id, JobPosting.company_id, JobPosting.company_name, JobPosting.title_norm, JobPosting.city_norm,
        JobPosting.posted_at, JobPosting.first_seen_at, JobPosting.duplicate_candidate_of_id,
    )).all()
    keys = {r.id: f"{r.company_id or fold(r.company_name or '')}|{r.title_norm}|{r.city_norm or ''}" for r in rows}
    items = [(r.id, keys.get(r.duplicate_candidate_of_id, keys[r.id]), r.posted_at or r.first_seen_at) for r in rows]
    reopened = dict(session.execute(
        select(JobChange.job_posting_id, func.count())
        .where(JobChange.change_type == "reopened").group_by(JobChange.job_posting_id)
    ).all())
    return repost_counts(items, get_settings().repost_window_days, reopened)


def is_probable_duplicate(
    title_norm_a: str, title_norm_b: str, simhash_a: str | None = None, simhash_b: str | None = None,
    threshold: float = JARO_WINKLER_THRESHOLD,
) -> bool:
    similarity = title_similarity(title_norm_a, title_norm_b)
    if simhash_a and simhash_b:
        return similarity >= threshold and hamming(simhash_a, simhash_b) <= SIMHASH_MAX_DISTANCE
    return similarity >= TITLE_ONLY_THRESHOLD
