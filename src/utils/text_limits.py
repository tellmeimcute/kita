import unicodedata

ELLIPSIS = "…"
TRAILING_CATEGORIES = frozenset({"Cf", "Zs"})


def utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def truncate_utf16(value: str, limit: int) -> str:
    if utf16_length(value) <= limit:
        return value

    budget = limit - utf16_length(ELLIPSIS)
    if budget <= 0:
        return ""

    kept = []
    used = 0
    for char in value:
        width = utf16_length(char)
        if used + width > budget:
            break
        kept.append(char)
        used += width

    while kept and unicodedata.category(kept[-1]) in TRAILING_CATEGORIES:
        kept.pop()

    return "".join(kept) + ELLIPSIS
