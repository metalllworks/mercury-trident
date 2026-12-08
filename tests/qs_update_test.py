"""Quicksilver update notice check, run with --test inside a copy whose VERSION is set lower than the newest release."""
def run(app):
    yield ("sleep", 4)
    w = app.get_active_window()
    app.check_updates(True)
    yield ("sleep", 8)
    from gi.repository import Gtk
    texts = [l.get_text() for b in w.info_box.get_children() for l in b.get_content_area().get_children() if isinstance(l, Gtk.Label)]
    buttons = [c.get_label() for b in w.info_box.get_children() for c in b.get_action_area().get_children()]
    print("infobar", texts, buttons)
    assert any(" is out (you have 2.0.0)" in t for t in texts), texts
    yield ("shot", "/repo/out/qs-update.png")
    print("QS UPDATE NOTICE OK")
    app.quit()
