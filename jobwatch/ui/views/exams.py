import html
import json
from collections import Counter
from datetime import datetime

import streamlit as st

from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.ui.common import MONTHS, icon, page_head, stat_tiles

EXAMS_PATH = PROJECT_ROOT / "data" / "sinavli_alimlar.json"
EXAM_STATUS = {"acik": ("Başvuru açık", "stack"), "yakinda": ("Başvuru yakında", "cat"),
               "sinav": ("Sınav süreci sürüyor", "new"), "bitti": ("Takvim geçti", "sen")}


def exam_day(text: str | None):
    return datetime.strptime(text, "%Y-%m-%d").date() if text else None


def day_text(day) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def days_left(day, today) -> str:
    days = (day - today).days
    if days < 0:
        return "geçti"
    if days == 0:
        return "bugün"
    if days == 1:
        return "yarın"
    return f"{days} gün sonra"


def exam_status(item: dict, today) -> tuple[str, int, object]:
    start, end = (exam_day(d) for d in item["basvuru"])
    if start and today < start:
        return "yakinda", 0, None
    if end and today <= end:
        return "acik", 0, None
    for index, (_, first, last) in enumerate(item["asamalar"]):
        if first is None or exam_day(last or first) >= today:
            known = [exam_day(x) for _, a, b in item["asamalar"] for x in (a, b) if x] + [d for d in (start, end) if d]
            if first is None and known and (today - max(known)).days > 90:
                break
            return "sinav", index, exam_day(first)
    return "bitti", len(item["asamalar"]), None


def exam_card(item: dict, today) -> str:
    e = html.escape
    status, next_index, _ = exam_status(item, today)
    label, tone = EXAM_STATUS[status]
    start, end = (exam_day(d) for d in item["basvuru"])
    if start and end:
        apply_text = f"{day_text(start)} – {day_text(end)}"
    elif end:
        apply_text = f"son gün {day_text(end)}"
    else:
        apply_text = "tarih bulunamadı"
    stages = []
    for index, (name, first, last) in enumerate(item["asamalar"]):
        a, b = exam_day(first), exam_day(last)
        if a is None:
            when = "tarih açıklanmadı"
        elif b:
            when = f"{day_text(a)} – {day_text(b)}"
        else:
            when = day_text(a)
        state = ""
        if index < next_index:
            state = "past"
        elif index == next_index and status == "sinav":
            state = "next"
        extra = ""
        if state == "next" and a:
            extra = f" · {days_left(a, today)}"
        stages.append(f"<div class='jw-stage {state}'>{e(name)} <span>· {e(when)}{e(extra)}</span></div>")
    facts = [item["tur"]]
    if item["kisi"]:
        facts.append(f"{item['kisi']} kişi")
    facts.append(item["yer"])
    facts = " · ".join(e(str(x)) for x in facts if x)
    links = " · ".join(f"<a href='{e(url)}' target='_blank'>{e(name)}</a>" for name, url in item["kaynaklar"])
    bt = "" if item["bt_ozel"] else "<span class='jw-pill sen'>BT'ye özel değil</span>"
    return (
        f"<div class='jw-top'><span class='jw-co'>{e(item['kurum'])}</span><span class='jw-sec'>{e(item['sektor'])}</span>"
        f"<span class='jw-pill {tone}'>{label}</span></div>"
        f"<div class='jw-exam-title'>{e(item['kadro'])}</div>"
        f"<div class='jw-meta'><span>{facts}</span></div>"
        f"<div class='jw-meta'><span>{icon('event')}Başvuru: {e(apply_text)}</span>{bt}</div>"
        f"<div class='jw-stages'>{''.join(stages)}</div>"
        f"<div class='jw-exam-note'>{e(item['sartlar'])}</div>"
        f"<div class='jw-exam-src'>{e(item['dogrulama'])} · {links}</div>"
    )


def page_exams() -> None:
    data = json.loads(EXAMS_PATH.read_text(encoding="utf-8"))
    today = now().date()
    order = list(EXAM_STATUS)
    items = sorted(data["ilanlar"], key=lambda i: (order.index(exam_status(i, today)[0]),
                                                  exam_status(i, today)[2] or datetime.max.date()))
    counts = Counter(exam_status(i, today)[0] for i in items)
    page_head("Sınavlı alımlar", f"Sınavla kadroya alan kurumların 2026 BT ilanları · "
                                 f"güncelleme {day_text(exam_day(data['guncelleme']))}")
    stat_tiles([("Başvuru açık", counts["acik"] + counts["yakinda"], "g"), ("Sınav süreci sürüyor", counts["sinav"], "a"),
                ("Takvim geçti", counts["bitti"], "b")])
    st.caption(data["not"])
    cols = st.columns(2, gap="medium")
    for index, item in enumerate(items):
        with cols[index % 2].container(border=True, key=f"exam-{index}"):
            st.html(exam_card(item, today))
