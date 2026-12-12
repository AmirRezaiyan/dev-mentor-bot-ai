"""Canonical skill keys used by progress-based feedback and challenge targeting."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class SkillDefinition:
    key: str
    name: str
    category: str
    aliases: tuple[str, ...] = ()


SKILL_CATALOG = {
    item.key: item
    for item in (
        SkillDefinition("problem_solving", "Problem solving", "reasoning", ("problem solving", "حل مسئله")),
        SkillDefinition("error_handling", "Error handling", "quality", ("exceptions", "مدیریت خطا")),
        SkillDefinition("testing", "Automated testing", "quality", ("unit testing", "تست نویسی")),
        SkillDefinition("oop", "Object-oriented programming", "design", ("object oriented", "شی گرایی")),
        SkillDefinition("data_structures", "Data structures", "fundamentals", ("ساختمان داده",)),
        SkillDefinition("algorithm_complexity", "Algorithm complexity", "fundamentals", ("big o", "پیچیدگی الگوریتم")),
        SkillDefinition("database_design", "Database design", "data", ("schema design", "طراحی پایگاه داده")),
        SkillDefinition("clean_code", "Clean code", "quality", ("readability", "خوانایی کد")),
        SkillDefinition("async_programming", "Asynchronous programming", "language", ("async", "برنامه نویسی ناهمگام")),
        SkillDefinition("api_design", "API design", "web", ("rest api", "طراحی api")),
        SkillDefinition("security", "Application security", "security", ("امنیت",)),
        SkillDefinition("performance", "Performance", "quality", ("optimization", "بهینه سازی")),
    )
}

_ALIAS_TO_KEY = {
    re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", alias.casefold()).strip(): key
    for key, definition in SKILL_CATALOG.items()
    for alias in (key, definition.name, *definition.aliases)
}


def normalize_skill_key(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", value.casefold()).strip()
    return _ALIAS_TO_KEY.get(normalized)


def get_skill_definition(key: str) -> SkillDefinition | None:
    return SKILL_CATALOG.get(key)
