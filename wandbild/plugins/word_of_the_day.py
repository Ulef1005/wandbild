"""One word and its meaning each day, chosen from our own word lists without a network."""
from zoneinfo import ZoneInfo

from wandbild.kit import Card, NeedsSetup, choice, plugin

VIENNA = ZoneInfo("Europe/Vienna")

WORDS_DE = (
    ("Abendrot", "Rötliche Färbung des Himmels kurz nach Sonnenuntergang."),
    ("Augenmaß", "Sicheres Gefühl für das richtige Verhältnis oder die passende Menge."),
    ("Bauchgefühl", "Unmittelbare Ahnung ohne langes Nachdenken."),
    ("Bergluft", "Frische, klare Luft in höheren Lagen."),
    ("Dämmerung", "Übergangszeit zwischen Tag und Nacht mit gedämpftem Licht."),
    ("Echolot", "Gerät, das Tiefen mithilfe von zurückgeworfenem Schall misst."),
    ("Fährte", "Deutliche Spur, die jemand oder ein Tier hinterlässt."),
    ("Federleicht", "So leicht, dass es kaum zu spüren ist."),
    ("Fernweh", "Starkes Verlangen, in die Ferne zu reisen und Neues zu sehen."),
    ("Fingerspitzengefühl", "Behutsamer und treffsicherer Umgang mit heiklen Dingen."),
    ("Flusslauf", "Der Weg, den ein Fluss durch die Landschaft nimmt."),
    ("Frohmut", "Zuversichtliche, heitere Grundstimmung."),
    ("Gedankensprung", "Plötzlicher Wechsel zu einem anderen Thema beim Denken oder Sprechen."),
    ("Gelassenheit", "Innere Ruhe, die sich von Unruhe nicht leicht anstecken lässt."),
    ("Gipfelkreuz", "Kreuz auf dem höchsten Punkt eines Berges als Wegmarke."),
    ("Glückspilz", "Mensch, dem oft unerwartet Gutes widerfährt."),
    ("Heimkehr", "Das Zurückkommen an den Ort, an dem man zu Hause ist."),
    ("Herbstlaub", "Verfärbte, herabgefallene Blätter am Ende des Jahres."),
    ("Horizont", "Linie in der Ferne, an der Himmel und Erde sich zu berühren scheinen."),
    ("Klangfarbe", "Eigenart eines Tons, an der man ein Instrument oder eine Stimme erkennt."),
    ("Kopfzerbrechen", "Längeres Grübeln über eine schwierige Frage."),
    ("Kurzweil", "Angenehme Beschäftigung, bei der die Zeit rasch vergeht."),
    ("Lebensfreude", "Dankbare Begeisterung für die schönen Seiten des Alltags."),
    ("Lichtblick", "Kleines Zeichen der Hoffnung in einer schwierigen Lage."),
    ("Luftschloss", "Schöner Traum oder Plan ohne festen Boden in der Wirklichkeit."),
    ("Morgentau", "Feine Wassertropfen, die sich nach einer kühlen Nacht auf Gräsern sammeln."),
    ("Nachklang", "Eindruck oder Ton, der noch eine Weile anhält."),
    ("Nachteule", "Person, die spät abends besonders wach und tätig ist."),
    ("Rückenwind", "Wind von hinten, im übertragenen Sinn hilfreiche Unterstützung."),
    ("Schneeflocke", "Zartes Eiskristallgebilde, das im Winter lautlos zu Boden sinkt."),
    ("Seelenruhe", "Tiefe, unerschütterliche Gelassenheit."),
    ("Sommersonnenwende", "Tag des Jahres mit dem längsten Tageslicht auf einer Erdhalbkugel."),
    ("Spurensuche", "Aufmerksames Nachforschen nach Hinweisen aus früherer Zeit."),
    ("Sternklar", "Ohne Wolken, sodass die Sterne deutlich sichtbar sind."),
    ("Vorfreude", "Freudige Erwartung auf etwas Schönes, das bald geschieht."),
    ("Wanderlust", "Lust darauf, zu Fuß unterwegs zu sein und die Umgebung zu erkunden."),
)

WORDS_EN = (
    ("Alpenglow", "A warm reddish light on mountain peaks near sunrise or sunset."),
    ("Amble", "To walk at a slow, easy pace without hurrying."),
    ("Bask", "To rest happily in steady warmth or gentle light."),
    ("Brisk", "Cool, lively, and refreshing, often describing weather or a walk."),
    ("Canopy", "The high leafy roof formed by the tops of forest trees."),
    ("Driftwood", "Weathered wood carried by water and left along a shore."),
    ("Dusk", "The soft half-light just after the sun has gone down."),
    ("Ember", "A small piece of glowing wood or coal left in a fading fire."),
    ("Fathom", "To understand something deeply after careful thought."),
    ("Glimmer", "A faint, unsteady shine or a small hint of hope."),
    ("Harbour", "A sheltered stretch of water where boats can rest safely."),
    ("Hearth", "The warm floor of a fireplace, often a symbol of home."),
    ("Hush", "A sudden, calm quiet that settles over a place."),
    ("Kindred", "Sharing similar tastes, feelings, or a quiet sense of belonging."),
    ("Linger", "To stay a little longer than needed out of pleasure or reluctance."),
    ("Lull", "A brief pause of calm during wind, rain, or busy activity."),
    ("Meadow", "An open field of grass and wild flowers."),
    ("Mirth", "Lighthearted amusement that easily turns into laughter."),
    ("Mist", "A thin veil of water droplets hanging low above the ground."),
    ("Murmur", "A low, steady sound like distant water or soft voices."),
    ("Nook", "A small, tucked-away corner that feels cosy and sheltered."),
    ("Orchard", "A piece of land planted with fruit trees in neat rows."),
    ("Patter", "The quick, gentle tapping sound of light rain or footsteps."),
    ("Quaint", "Charming in a slightly old-fashioned or unusual way."),
    ("Ripples", "Small, spreading rings across the surface of calm water."),
    ("Saunter", "To stroll calmly with relaxed steps and nowhere urgent to be."),
    ("Solace", "Quiet comfort found in times of sadness or worry."),
    ("Stillness", "Deep calm with neither movement nor sound."),
    ("Sundial", "An instrument that tells the time by the shadow of a pointer."),
    ("Thicket", "A dense cluster of shrubs and low trees."),
    ("Tranquil", "Free from disturbance and filled with steady peace."),
    ("Twilight", "The dim light in the sky before sunrise or after sunset."),
    ("Verdant", "Lush and bright green with fresh grass or leaves."),
    ("Vista", "A wide, pleasing view seen down a path or across a valley."),
    ("Wander", "To move slowly from place to place without a fixed route."),
    ("Yonder", "At some distance over there, usually within sight."),
)


@plugin("word_of_the_day", "Word of the day", about="A word and its meaning each day", icon="note", every="1h",
        settings=[choice("language", "Language", [("de", "German"), ("en", "English")], default="de")],
        sample={"card": Card("Wort des Tages", value="Abendleuchten",
                             text="Warmes Licht am Himmel kurz vor der Dämmerung.", icon="note")})
def word_of_the_day(settings, home):
    language = settings.get("language")
    if language == "de":
        title, words = "Wort des Tages", WORDS_DE
    elif language == "en":
        title, words = "Word of the day", WORDS_EN
    else:
        raise NeedsSetup("Choose German or English as the language.")
    day = home.now.astimezone(VIENNA).date()
    word, meaning = words[day.toordinal() % len(words)]
    return Card(title, value=word, text=meaning, icon="note")
