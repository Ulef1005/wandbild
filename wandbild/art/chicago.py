"""The Art Institute of Chicago: only works in the public domain."""
import urllib.parse

from wandbild.kit import Work, art_source

FIELDS = "id,title,artist_title,date_display,image_id,is_public_domain"


@art_source("chicago", "Art Institute of Chicago", about="From Hokusai to Seurat, free to use")
def chicago(words, home):
    data = home.json("https://api.artic.edu/api/v1/artworks/search?" + urllib.parse.urlencode(
        {"q": words, "limit": 24, "fields": FIELDS, "query[bool][must][0][term][is_public_domain]": "true",
         "query[bool][must][1][term][artwork_type_id]": 1}), {"AIC-User-Agent": "wandbild"})
    image = "https://www.artic.edu/iiif/2/{}/full/{},/0/default.jpg"
    return [Work(str(item["id"]), item["title"], item.get("artist_title") or "", item.get("date_display") or "",
                 image.format(item["image_id"], 400), image.format(item["image_id"], 1686),
                 f"https://www.artic.edu/artworks/{item['id']}", "CC0 1.0", "Art Institute of Chicago")
            for item in data["data"] if item.get("is_public_domain") and item.get("image_id")]
