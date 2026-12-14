---
audience: developer
verified: 0.1
---

# Developer docs

For anyone who programs against Wandbild (API, command-line tool, MCP) or works on it. They follow the Google developer documentation style guide and have five page types: tutorial, how-to, concept, reference, and runbook.

- [Code reference](code-reference.md) is generated from the docstrings.
- [Add a plug-in](add-a-plugin.md): bring a new data source to Wandbild; `GET /api/v1/preview/gallery` shows every plug-in with its sample.
- [Add a display](add-a-display.md): drive a new kind of screen.
- [Send a screen or a picture to a display](send-to-a-display.md): show something now from a script or a shortcut, with a caller per tool.
- [Build a plug-in with an AI coding assistant](build-a-plugin-with-ai.md): a prompt to paste, and the checks to run yourself.

<!-- Add pages here and in nav: of mkdocs.yml. Generated references (an OpenAPI file, an MCP tool list) print through a markdown-exec block at build time; a page you write by hand takes `audience: developer` and `verified: x.y` in its front matter. -->
