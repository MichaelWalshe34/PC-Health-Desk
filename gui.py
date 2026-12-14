"""Launch the PC Health Desk desktop client."""
import sys
from desktop.window import application, Window


if __name__ == "__main__":
    app = application()
    window = Window(demo="--demo" in sys.argv[1:])
    window.show()
    sys.exit(app.exec())
