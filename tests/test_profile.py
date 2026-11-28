"""Full stack profili kuralı (pipeline/profile.py)."""

import json
from datetime import datetime
from types import SimpleNamespace

from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.dedup import repost_counts
from jobwatch.pipeline.normalize import extract_tech_tags
from jobwatch.pipeline.profile import (
    fit_score,
    fits_fullstack,
    knows_main,
    stack_label,
    stack_parts,
    tech_hits,
)


def cls(category, ring="core", is_software=True):
    return SimpleNamespace(category=category, ring=ring, is_software=is_software)


def tags(*names):
    return json.dumps(list(names))


def test_stack_parts_from_category_and_tags():
    assert stack_parts(cls("fullstack"), tags()) == {"back", "front"}
    assert stack_parts(cls("developer_general"), tags("Java", "React", "Oracle")) == {"back", "front", "db"}
    assert stack_label(cls("architect_techlead"), tags("Java", "Oracle")) == "Back · DB"


def test_fits_fullstack():
    assert fits_fullstack(cls("backend"), tags("Java"))
    assert fits_fullstack(cls("developer_general"), tags())
    assert fits_fullstack(cls("architect_techlead"), tags(".NET", "Angular"))
    assert not fits_fullstack(cls("architect_techlead"), tags("Java", "Oracle"))
    assert not fits_fullstack(cls("developer_general"), tags("Swift"))
    assert not fits_fullstack(cls("dba"), tags("SQL Server"))
    assert not fits_fullstack(cls("ba_it", ring="it_adjacent"), tags("Java", "React"))
    assert not fits_fullstack(None, tags("Java", "React"))


def test_tech_hits_keeps_known_order():
    assert tech_hits(tags("Java", ".NET", "Oracle"), [".NET", "Oracle", "React"]) == [".NET", "Oracle"]
    assert tech_hits(None, [".NET"]) == []


def test_fit_score_prefers_known_languages():
    known = [".NET", "Angular", "Oracle", "Docker", "Kubernetes", "CI/CD"]
    assert fit_score(tags(".NET"), known) == 10
    assert fit_score(tags("Java", "Oracle", "Docker", "Kubernetes", "CI/CD"), known) == -4
    assert fit_score(tags(".NET", "Angular", "Oracle"), known) == 23
    assert fit_score(tags("Oracle", "Docker"), known) == 4
    assert fit_score(tags(), known) == 0
    assert knows_main(tags(".NET"), known)
    assert not knows_main(tags("Java", "Docker"), known)


def test_repost_counts():
    nov = lambda day, hour=0: datetime(2026, 11, day, hour)
    items = [(1, "ing|backend engineer|istanbul", nov(17)), (2, "ing|backend engineer|istanbul", nov(23)),
             (3, "ing|backend engineer|istanbul", nov(23, 15)), (4, "akbank|qa|istanbul", nov(20))]
    result = repost_counts(items, reopened={4: 1})
    assert result[1] == (0, [])
    assert result[2] == (1, [nov(17)])
    assert result[3] == (1, [nov(17)])
    assert result[4] == (1, [])


def test_word_boundary_tech_tags_match():
    text = "c# .net core, ef core, redux, rest servisleri, git, sql, ddd ve cqrs"
    tags = extract_tech_tags(text, get_taxonomy().tech_patterns)
    for tag in ("Entity Framework", "Redux", "REST API", "Git", "SQL", "Clean Architecture"):
        assert tag in tags
    assert "Redux" not in extract_tech_tags("reduxion", get_taxonomy().tech_patterns)
