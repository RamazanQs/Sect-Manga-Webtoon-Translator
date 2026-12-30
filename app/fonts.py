from __future__ import annotations

from pathlib import Path

from settings import APP_DIR

FONT_DIR = APP_DIR / "fonts"

# family is the name the typesetting engine and Qt use. file is used for preview.
FONTS = [
    {"label": "Comic Neue", "family": "Comic Neue", "file": FONT_DIR / "ComicNeue-Bold.ttf"},
    {"label": "Bangers", "family": "Bangers", "file": FONT_DIR / "Bangers-Regular.ttf"},
    {"label": "Patrick Hand", "family": "Patrick Hand", "file": FONT_DIR / "PatrickHand-Regular.ttf"},
    {"label": "Nunito", "family": "Nunito", "file": FONT_DIR / "Nunito-Bold.ttf"},
    {"label": "Fredoka", "family": "Fredoka", "file": FONT_DIR / "Fredoka-SemiBold.ttf"},
    {"label": "Baloo 2", "family": "Baloo 2", "file": FONT_DIR / "Baloo2-Bold.ttf"},
    {"label": "Sniglet", "family": "Sniglet", "file": FONT_DIR / "Sniglet-ExtraBold.ttf"},
    {"label": "Boogaloo", "family": "Boogaloo", "file": FONT_DIR / "Boogaloo-Regular.ttf"},
    {"label": "Pangolin", "family": "Pangolin", "file": FONT_DIR / "Pangolin-Regular.ttf"},
    {"label": "Short Stack", "family": "Short Stack", "file": FONT_DIR / "ShortStack-Regular.ttf"},
    {"label": "Indie Flower", "family": "Indie Flower", "file": FONT_DIR / "IndieFlower-Regular.ttf"},
    {"label": "Architects Daughter", "family": "Architects Daughter", "file": FONT_DIR / "ArchitectsDaughter-Regular.ttf"},
    {"label": "Comic Sans MS", "family": "Comic Sans MS", "file": Path(r"C:\Windows\Fonts\comic.ttf")},
    {"label": "Segoe Print", "family": "Segoe Print", "file": Path(r"C:\Windows\Fonts\segoepr.ttf")},
    {"label": "Ink Free", "family": "Ink Free", "file": Path(r"C:\Windows\Fonts\Inkfree.ttf")},
    {"label": "Luckiest Guy", "family": "Luckiest Guy", "file": FONT_DIR / "LuckiestGuy-Regular.ttf"},
    {"label": "Cherry Bomb One", "family": "Cherry Bomb One", "file": FONT_DIR / "CherryBombOne-Regular.ttf"},
    {"label": "Fuzzy Bubbles", "family": "Fuzzy Bubbles", "file": FONT_DIR / "FuzzyBubbles-Bold.ttf"},
    {"label": "Paytone One", "family": "Paytone One", "file": FONT_DIR / "PaytoneOne-Regular.ttf"},
    {"label": "Rowdies", "family": "Rowdies", "file": FONT_DIR / "Rowdies-Bold.ttf"},
    {"label": "Coiny", "family": "Coiny", "file": FONT_DIR / "Coiny-Regular.ttf"},
    {"label": "Righteous", "family": "Righteous", "file": FONT_DIR / "Righteous-Regular.ttf"},
    {"label": "Varela Round", "family": "Varela Round", "file": FONT_DIR / "VarelaRound-Regular.ttf"},
    {"label": "Poppins", "family": "Poppins", "file": FONT_DIR / "Poppins-Bold.ttf"},
    {"label": "Rounded Mplus 1c", "family": "Rounded Mplus 1c", "file": FONT_DIR / "MplusRounded1c-Bold.ttf"},
]


def install_bundled_fonts(engine_dir: Path) -> None:
    target = engine_dir / "fonts"
    target.mkdir(parents=True, exist_ok=True)
    for item in FONTS:
        source = Path(item["file"])
        if source.exists() and source.parent == FONT_DIR:
            dest = target / source.name
            if not dest.exists() or dest.stat().st_size != source.stat().st_size:
                try:
                    dest.write_bytes(source.read_bytes())
                except OSError:
                    if not dest.exists():
                        raise
