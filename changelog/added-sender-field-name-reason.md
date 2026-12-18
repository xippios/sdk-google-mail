- The README and the docstrings of `SearchRow` and `ComposePreview` say why an answer names
  the sender `from_`: sdk-core's conventions §3 keep a field under its Python name, `from`
  being a keyword of Python, so an agent reads the name that a Python caller reads.
  (https://github.com/xippios/sdk-google-mail/issues/120)
