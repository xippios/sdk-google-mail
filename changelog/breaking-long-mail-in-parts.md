- `get_message` answers a text past the result cap in parts, where 0.4.0 answered it whole to
  a Python caller and over MCP as a preview whose inner JSON did not parse: `start` and `limit`
  pick a window of the text and the HTML, each part the most that fits, and a part short of
  the end names in `meta.notes` the lengths and the `start` to resume with. `get_thread` and
  `get_draft` cut such a text to what their answer carries, with a note that names
  `get_message` for the rest. A message that fits the cap comes whole, as before.
  (ADR-0002, https://github.com/xippios/sdk-google-mail/issues/38)
