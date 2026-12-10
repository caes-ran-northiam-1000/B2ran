"""Local KaTeX canvas shell and safe Markdown-to-HTML rendering."""
from __future__ import annotations

from pathlib import Path
from markdown_it import MarkdownIt


ASSET_DIR = Path(__file__).with_name("assets") / "katex"


def render_markdown(markdown: str) -> str:
    """Render note Markdown with raw HTML disabled before it reaches WebEngine."""
    return MarkdownIt("commonmark", {"html": False}).render(markdown or "")


def canvas_shell() -> str:
    """Return a static local page; note content is injected separately as HTML."""
    return """<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'self' file:; style-src 'self' 'unsafe-inline' file:; script-src 'self' file: 'unsafe-inline'; font-src 'self' file: data:; img-src data:">
<link rel="stylesheet" href="katex.min.css">
<script src="katex.min.js"></script>
<script src="auto-render.min.js"></script>
<style>
html,body{margin:0;min-height:100%;background:var(--bg);color:var(--fg)}
body{box-sizing:border-box;padding:22px 26px 70px;font:15px/1.7 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
::-webkit-scrollbar{width:14px;height:14px}::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--scrollbar);border:4px solid transparent;background-clip:padding-box;border-radius:999px}
::-webkit-scrollbar-thumb:hover{background:var(--scrollbar-hover);border-width:3px}
#note{max-width:900px;margin:0 auto}p{margin:.65em 0 1em}h1,h2,h3,h4,h5,h6{line-height:1.3;margin:1.2em 0 .55em}
pre,code{font-family:ui-monospace,SFMono-Regular,monospace}code{background:var(--code);padding:.12em .3em;border-radius:4px}pre{background:var(--code);padding:14px;border-radius:8px;overflow:auto}pre code{background:none;padding:0}
blockquote{margin:1em 0;padding:.1em 1em;border-left:3px solid var(--muted);color:var(--muted)}
table{border-collapse:collapse}th,td{padding:6px 10px;border:1px solid var(--muted)}a{color:var(--link);pointer-events:none}img{max-width:100%}
.katex-display{overflow-x:auto;overflow-y:hidden;padding:.25em 0}.math-error{color:#c33;white-space:pre-wrap}
</style></head><body><main id="note"></main>
<script>
function renderNote(markup, theme){
  const dark = theme === 'dark';
  document.documentElement.style.setProperty('--bg', dark ? '#292b2f' : '#ffffff');
  document.documentElement.style.setProperty('--fg', dark ? '#e7e7e7' : '#242424');
  document.documentElement.style.setProperty('--code', dark ? '#202124' : '#f1f1ee');
  document.documentElement.style.setProperty('--muted', dark ? '#a5a5a5' : '#737373');
  document.documentElement.style.setProperty('--link', dark ? '#9bb8f0' : '#526c9d');
  document.documentElement.style.setProperty('--scrollbar', dark ? 'rgba(165,165,165,.36)' : 'rgba(115,115,115,.3)');
  document.documentElement.style.setProperty('--scrollbar-hover', dark ? 'rgba(165,165,165,.68)' : 'rgba(115,115,115,.65)');
  document.getElementById('note').innerHTML = markup;
  if (window.renderMathInElement) renderMathInElement(document.getElementById('note'), {
    delimiters:[{left:'$$',right:'$$',display:true},
      {left:'\\\\[',right:'\\\\]',display:true},
      {left:'\\\\(',right:'\\\\)',display:false},{left:'$',right:'$',display:false}],
    throwOnError:false,ignoredTags:['script','noscript','style','textarea','pre','code']
  });
}
</script></body></html>"""
