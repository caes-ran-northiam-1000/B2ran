from manas_notes.math_canvas import canvas_shell, render_markdown


def test_math_source_survives_markdown_rendering():
    rendered = render_markdown("Inline $x^2$ and display:\n\n$$\ny=x+1\n$$")
    assert "$x^2$" in rendered
    assert "$$\ny=x+1\n$$" in rendered


def test_note_html_is_escaped_before_webengine_injection():
    rendered = render_markdown("<script>alert('x')</script>\n\n$x$")
    assert "<script>alert" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "$x$" in rendered


def test_canvas_uses_bundled_katex_and_math_delimiters():
    page = canvas_shell()
    assert 'src="katex.min.js"' in page
    assert 'src="auto-render.min.js"' in page
    assert "left:'$$',right:'$$',display:true" in page
    assert "left:'\\\\(',right:'\\\\)',display:false" in page
