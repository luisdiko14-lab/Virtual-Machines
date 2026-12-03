"""Small server-rendered interface components shared by the dashboard."""

from markupsafe import Markup, escape


NAVIGATION = (
    ("play", "Play", "PLAY"),
    ("library", "Library", "LIBRARY"),
    ("saves", "Save data", "SAVES"),
    ("settings", "Settings", "SYSTEM"),
)


def render_navigation(active: str = "play") -> Markup:
    items = []
    for key, label, short in NAVIGATION:
        selected = " is-active" if key == active else ""
        items.append(
            f'<button class="nav-item{selected}" data-view="{escape(key)}" '
            f'aria-current="{"page" if key == active else "false"}">'
            f'<span class="nav-glyph" aria-hidden="true">{escape(short[:1])}</span>'
            f'<span>{escape(label)}</span></button>'
        )
    return Markup("".join(items))


def render_stat(label: str, value: str, detail: str, icon: str) -> Markup:
    return Markup(
        '<article class="stat glass-panel">'
        f'<div class="stat-icon" aria-hidden="true">{escape(icon)}</div>'
        f'<div><span class="eyebrow">{escape(label)}</span>'
        f'<strong>{escape(value)}</strong><small>{escape(detail)}</small></div>'
        "</article>"
    )


def dashboard_stats() -> Markup:
    return Markup("".join((
        render_stat("PLATFORM", "NES Cloud", "JSNES · 8-bit system", "N"),
        render_stat("SESSION", "Guest library", "Private to this browser", "G"),
        render_stat("SAVES", "Auto + manual", "Archive-backed progress", "S"),
    )))