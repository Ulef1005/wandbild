"""The demo's cards and TV: invented answers in place of the network. The screenshot script puts this file into the
plugins folder of its demo home, where it replaces the shipped add-ons with the same ids."""
from wandbild.kit import Card, Display, Item, On, display, plugin, text

COMING = Card("Coming up", items=[Item("Swimming, Mia", "15:30"), Item("Dentist, Jonas", "Fri 08:15"), Item("Concert", "Sat 19:30")],
              icon="calendar")
BINS = Card("Bins", items=[Item("Paper", "Tomorrow")], icon="bin")


@plugin("weather", "Weather", about="Now and the next days", icon="snow", settings=[text("place", "Place")],
        sample={"place": "Vienna"})
def weather(settings, home):
    return Card(settings["place"], "−2", "°", "Snow until the afternoon", icon="snow", facts={"weather": "snow"})


@plugin("calendar", "Calendar", about="What comes next in any calendar", icon="calendar", settings=[], sample={"card": COMING})
def calendar(settings, home):
    return COMING


@plugin("bins", "Bins", about="Which bin goes out", icon="bin", settings=[], sample={"card": BINS})
def bins(settings, home):
    return BINS


@display("samsung-frame", "Samsung The Frame", about="The TV that hangs like a picture. Tested with the 2022 model", icon="frame",
         settings=[text("address", "Address", help="On the TV: Settings, General, Network, Network status, IP settings")])
class DemoFrame(Display):
    def status(self):
        return On()

    def show(self, jpeg):
        pass
