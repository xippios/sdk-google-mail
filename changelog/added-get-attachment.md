- `get_attachment` reads one attachment of a message by the `attachment_id` that `get_message`
  lists: a text file as its text, a PDF as the text of its pages and anything else as
  Gmail's base64, `form` naming which, and from Python the bytes whole in `content`. The read
  server serves it as `google_mail_get_attachment`. (ADR-0001,
  https://github.com/xippios/sdk-google-mail/issues/7)
