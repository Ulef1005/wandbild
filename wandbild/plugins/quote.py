"""One short public-domain quote a day with its author, kept locally without a network.

English and German texts: the original is exact, the other language is our own translation.
"""
from wandbild.kit import Card, plugin

# Each entry is (author, en, de). Every author died more than 70 years ago.
QUOTES = (
    # Poor Richard's Almanack, 1737
    ("Benjamin Franklin",
     "Well done is better than well said.",
     "Gut getan ist besser als gut gesagt."),
    # Poor Richard's Almanack
    ("Benjamin Franklin",
     "Lost time is never found again.",
     "Verlorene Zeit wird niemals wiedergefunden."),
    # Self-Reliance, 1841
    ("Ralph Waldo Emerson",
     "Trust thyself: every heart vibrates to that iron string.",
     "Vertraue dir selbst: Jedes Herz schwingt auf dieser eisernen Saite."),
    # Walden, 1854
    ("Henry David Thoreau",
     "Our life is frittered away by detail. Simplify, simplify.",
     "Unser Leben wird durch Kleinigkeiten verzettelt. Vereinfache, vereinfache."),
    # Second Inaugural Address, 1865
    ("Abraham Lincoln",
     "With malice toward none, with charity for all.",
     "Ohne Groll gegen irgendjemanden, mit Wohlwollen gegen alle."),
    # Hamlet, 1603
    ("William Shakespeare",
     "To thine own self be true.",
     "Sei dir selber treu."),
    # Faust, Prolog im Himmel, 1808 (German original; English is our translation)
    ("Johann Wolfgang von Goethe",
     "Man errs as long as he strives.",
     "Es irrt der Mensch, solang er strebt."),
    # Faust I, 1808 (German original; English is our translation)
    ("Johann Wolfgang von Goethe",
     "What you have inherited from your fathers, earn it to possess it.",
     "Was du ererbt von deinen Vätern hast, erwirb es, um es zu besitzen."),
    # Die Künstler, 1789 (German original; English is our translation)
    ("Friedrich Schiller",
     "Life is earnest, art is cheerful.",
     "Ernst ist das Leben, heiter ist die Kunst."),
    # Was ist Aufklärung?, 1784 (German original; English is our translation)
    ("Immanuel Kant",
     "Have courage to use your own understanding.",
     "Habe Mut, dich deines eigenen Verstandes zu bedienen."),
    # Kritik der praktischen Vernunft, 1788 (German original; English is our translation)
    ("Immanuel Kant",
     "The starry sky above me and the moral law within me.",
     "Der bestirnte Himmel über mir und das moralische Gesetz in mir."),
)


@plugin("quote", "Quote of the day", about="One short quote with its author", icon="note", every="1h",
        sample={"card": Card("Invented Author", text="Invented quote for a try-out.", icon="note")})
def quote(settings, home):
    author, en, de = QUOTES[home.today.toordinal() % len(QUOTES)]
    return Card(author, text=home.say(en, de), icon="note")
