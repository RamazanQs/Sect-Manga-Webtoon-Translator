from __future__ import annotations

import html
import json
from pathlib import Path

from PIL import Image

from i18n import current_language, t
from pdf_extract import list_images, natural_key


def result_images(project_dir: Path) -> list[Path]:
    result_dir = project_dir / "result"
    if not result_dir.is_dir():
        return []
    return sorted(
        [p for p in result_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}],
        key=lambda p: natural_key(p.name),
    )


def source_images(project_dir: Path) -> list[Path]:
    return [
        p
        for p in list_images(project_dir)
        if p.parent == project_dir
    ]


def write_reader(project_dir: Path, html_path: Path, title: str) -> None:
    translated = result_images(project_dir)
    originals = source_images(project_dir)
    original_by_stem = {p.stem: p for p in originals}
    rows = []
    for image in translated:
        original = original_by_stem.get(image.stem)
        original_src = f"proje/{original.name}" if original else ""
        rows.append(
            "<figure>"
            f'<img class="tr" src="proje/result/{html.escape(image.name)}" alt="">'
            + (
                f'<img class="raw" src="{html.escape(original_src)}" alt="">'
                if original_src
                else ""
            )
            + "</figure>"
        )
    lang = current_language().replace("_", "-")
    page = f"""<!DOCTYPE html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    html, body {{ margin: 0; background: #111; color: #eee; font-family: Segoe UI, sans-serif; }}
    header {{ position: sticky; top: 0; z-index: 2; display: flex; gap: 12px; align-items: center;
      padding: 10px 16px; background: rgba(17,17,17,.92); }}
    button {{ background: #2b2b2b; color: #fff; border: 0; border-radius: 8px; padding: 8px 12px; cursor: pointer; }}
    main {{ width: min(860px, 100%); margin: 0 auto; background: #fff; }}
    figure {{ margin: 0; padding: 0; line-height: 0; font-size: 0; }}
    img {{ display: block; width: 100%; height: auto; }}
    img.raw {{ display: none; }}
    body.show-raw img.tr {{ display: none; }}
    body.show-raw img.raw {{ display: block; }}
    .hint {{ opacity: .75; font-size: 13px; }}
  </style>
</head>
<body>
  <header>
    <strong>{html.escape(title)}</strong>
    <button id="toggle" type="button">{html.escape(t("show_original"))}</button>
    <span class="hint">{html.escape(t("scroll_hint"))}</span>
  </header>
  <main>
    {''.join(rows)}
  </main>
  <script>
    let raw = false;
    const button = document.getElementById('toggle');
    function apply() {{
      document.body.classList.toggle('show-raw', raw);
      button.textContent = raw ? {json.dumps(t("show_translation"))} : {json.dumps(t("show_original"))};
    }}
    button.onclick = () => {{ raw = !raw; apply(); }};
    window.addEventListener('keydown', (event) => {{
      if (event.key === 'f' || event.key === 'F') {{
        event.preventDefault();
        raw = !raw;
        apply();
      }}
    }});
  </script>
</body>
</html>
"""
    html_path.write_text(page, encoding="utf-8")


def write_pdf(project_dir: Path, pdf_path: Path) -> None:
    images = result_images(project_dir)
    if not images:
        raise RuntimeError(t("pdf_no_pages"))
    opened = []
    try:
        for path in images:
            image = Image.open(path).convert("RGB")
            opened.append(image)
        opened[0].save(pdf_path, save_all=True, append_images=opened[1:], resolution=110)
    finally:
        for image in opened:
            image.close()


def empty_translations(project_dir: Path) -> list[tuple[str, str]]:
    missing = []
    for json_path in project_dir.glob("imgtrans_*.json"):
        data = json.loads(json_path.read_text(encoding="utf-8"))
        for page, blocks in data.get("pages", {}).items():
            for block in blocks:
                source = " ".join(block.get("text") or []).strip()
                translation = (block.get("translation") or "").strip()
                if source and not translation:
                    missing.append((page, source))
    return missing
