"""The calendars plug-in under its old name: `wandbild/plugins/calendars/` (wandbild-private#35). The same module object, so a test
that patches `wandbild.calendars` patches the plug-in."""
import sys

from .plugins import calendars

sys.modules[__name__] = calendars
