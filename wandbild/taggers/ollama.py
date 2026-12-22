"""A model on your own computer, through Ollama: https://docs.ollama.com/api"""
import base64
import json

from wandbild.kit import NeedsSetup, Seen, Tagger, prompt, schema, tagger, text


@tagger("ollama", "Ollama", about="A model on your own computer. It is free, and slow without a graphics card.",
        settings=[text("address", "Address", help="Such as http://192.168.1.20:11434"),
                  text("model", "Model", default="qwen3-vl:8b", help="One that can see pictures")])
class Ollama(Tagger):
    def address(self):
        return self.settings["address"]

    def check(self):
        wanted = self.settings["model"] if ":" in self.settings["model"] else self.settings["model"] + ":latest"
        found = {model["name"]: model for model in self.home.json(self._url("tags"))["models"]}
        if wanted not in found:
            raise NeedsSetup(f"Ollama does not have this model yet. Run: ollama pull {self.settings['model']}")
        if found[wanted].get("remote_host"):
            raise NeedsSetup("This model runs on Ollama’s own servers, not on your computer. Choose another one.")

    def look(self, jpeg, tags):
        self.check()  # the name may mean another model by now
        answer = self.home.post(self._url("chat"), {
            "model": self.settings["model"], "stream": False, "format": schema(tags),
            "messages": [{"role": "user", "content": prompt(tags), "images": [base64.b64encode(jpeg).decode()]}]}, timeout=600)
        try:
            found = json.loads(answer["message"]["content"])
            return Seen(found["main"], found["background"])
        except (ValueError, KeyError, TypeError):  # it does not always keep to the form
            return Seen()

    def _url(self, what):
        return f"{self.settings['address'].rstrip('/')}/api/{what}"
