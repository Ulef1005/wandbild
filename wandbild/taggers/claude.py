"""Claude from Anthropic: https://platform.claude.com/docs/en/build-with-claude/vision"""
import base64
import json

from wandbild import web
from wandbild.kit import NeedsSetup, Seen, Tagger, choice, prompt, schema, secret, tagger

PLACE = "https://api.anthropic.com"
PRICES = {"claude-haiku-5-5": (.1, .5), "claude-sonnet-5-6": (2, 10)}  # dollars for a million tokens, in and out
MOST_IN, MOST_OUT = 2500, 2048  # tokens for one picture: a small copy is about 530, the question about 1000


@tagger("claude", "Claude", about="An online service from Anthropic. You pay for each picture.",
        settings=[secret("key", "API key", help="From platform.claude.com. It needs an account with credit."),
                  choice("model", "Model", (("claude-haiku-5-5", "Haiku, quick and cheap"), ("claude-sonnet-5-6", "Sonnet, looks closer")))])
class Claude(Tagger):
    def address(self):
        return PLACE

    def each(self):
        price = PRICES[self.settings["model"]]
        return (MOST_IN * price[0] + MOST_OUT * price[1]) / 1_000_000

    def check(self):
        try:
            self.home.json(f"{PLACE}/v1/models/{self.settings['model']}", self._headers())
        except web.NotAllowed:
            raise NeedsSetup("This key does not fit.") from None

    def look(self, jpeg, tags):
        try:
            answer = self.home.post(f"{PLACE}/v1/messages", {
                "model": self.settings["model"], "max_tokens": MOST_OUT,
                "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema(tags)}},
                "messages": [{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}},
                    {"type": "text", "text": prompt(tags)}]}]}, self._headers(), timeout=120)
        except web.HTTPFailed:
            raise NeedsSetup("Claude refused the request. Check that your account has credit.") from None
        price, used = PRICES[self.settings["model"]], answer["usage"]
        cost = (used["input_tokens"] * price[0] + used["output_tokens"] * price[1]) / 1_000_000
        if answer["stop_reason"] != "end_turn":  # it declined, or the answer was cut off: paid, and without a result
            return Seen(cost=cost)
        try:
            found = json.loads("".join(part["text"] for part in answer["content"] if part["type"] == "text"))
            return Seen(found["main"], found["background"], cost)
        except (ValueError, KeyError, TypeError):
            return Seen(cost=cost)

    def _headers(self):
        return {"x-api-key": self.settings["key"], "anthropic-version": "2026-10-21"}
