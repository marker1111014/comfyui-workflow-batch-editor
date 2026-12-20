import sys
import traceback

from PySide6.QtWidgets import QApplication

from core.logger import setup_logging
from ui.main_window import MainWindow
from ui.theme import build_dark_qss


def main() -> int:
    logger = setup_logging()

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Unhandled exception:\n%s", tb_text)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook

    app = QApplication(sys.argv)
    app.setApplicationName("ComfyBatchEditor")
    app.setStyleSheet(build_dark_qss())

    window = MainWindow()
    window.show()
    exit_code = app.exec()
    logger.info("Application exited with code %d", exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
