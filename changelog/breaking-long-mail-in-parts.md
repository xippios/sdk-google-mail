- `get_message` and `get_draft` answer a text past the result cap in parts, where 0.4.0
  answered it whole to a Python caller and over MCP as a preview whose inner JSON did not
  parse: `start` and `limit` pick a window of the text, and of the HTML that `get_message`
  shows on request, each part the most that fits, and a part short of the end names in
  `meta.notes` the lengths and the `start` to resume with. `get_thread` cuts no text, and a
  note names a message whose row alone passes the cap by its id and its place, with
  `get_message` for its text and the `start` that goes on with the thread. A message, a draft
  or a thread that fits the cap comes whole, as before, and so does a message or a draft whose
  answer leaves no room under the cap for a part of its text, over MCP as a preview of its
  first 64 KB.
  (ADR-0002, https://github.com/xippios/sdk-google-mail/issues/38,
  https://github.com/xippios/sdk-google-mail/issues/157)
