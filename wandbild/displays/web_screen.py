"""Any screen with a browser: a tablet, an old laptop, a Raspberry Pi. It fetches the picture itself."""
from wandbild.kit import Display, On, display


@display("web-screen", "Web screen", about="A tablet, computer or anything else with a browser", icon="browser", pulls=True)
class WebScreen(Display):
    """The page asks for the current picture, so there is nothing to send. A rest shows a black page."""

    def status(self):
        return On()

    def show(self, jpeg):
        pass
