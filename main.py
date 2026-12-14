"""Lingo: personal Indonesian <-> English translator and grammar checker."""
import logging
import sys
import threading

from app import system
from app.config import DATA_DIR
from app.core import App
from app.ui import UI

LOG_FILE = DATA_DIR / "lingo.log"


def setup_logging():
    """The windowed app has no console: send errors (including thread errors) to a file."""
    logging.basicConfig(
        filename=LOG_FILE, level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(threadName)s: %(message)s",
    )
    logging.getLogger("comtypes").setLevel(logging.WARNING)  # its cache-dir notices are noise
    sys.excepthook = lambda *exc: logging.critical("Unhandled error", exc_info=exc)
    threading.excepthook = lambda a: logging.error(
        "Error in thread %s", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def main():
    setup_logging()
    logging.info("Lingo starting")
    app = App()
    ui_ref = {}

    def show_from_other_instance():
        if "ui" in ui_ref:
            ui_ref["ui"].q.put(("show",))

    if not system.claim_single_instance(show_from_other_instance):
        logging.info("Already running: asked the other instance to show itself")
        return

    ui = ui_ref["ui"] = UI(app)
    ui.root.report_callback_exception = lambda *exc: logging.error("UI error", exc_info=exc)
    failed = app.apply_hotkeys()
    logging.info("Hotkeys: %s / %s%s", app.settings["hotkey_translate"], app.settings["hotkey_grammar"],
                 f" (failed: {failed})" if failed else "")
    if failed:
        ui.root.after(500, lambda: ui.toast("Hotkey sudah dipakai aplikasi lain: " + ", ".join(failed) + " (ganti di Settings)", 5000))
    ui.tray = system.start_tray(lambda: ui.q.put(("show",)), lambda: ui.q.put(("quit",)))
    threading.Thread(target=app.llm.warm_up, daemon=True).start()
    ui.run()
    logging.info("Lingo stopped")


if __name__ == "__main__":
    main()
