- `update_draft` replaces the message of a stored draft and `send_draft` sends a stored
  draft to its recipients, each a preview unless called with `confirm=True`, as the write
  server's `google_mail_update_draft` and `google_mail_send_draft`. Both previews read the
  draft first and refuse an id that names no draft, and that of `send_draft` shows the
  draft's headers, first lines and attachments and whether it has a plain text and an HTML
  part. A reply draft stays in its conversation only when `update_draft` is given
  `in_reply_to_message_id` again. (https://github.com/xippios/sdk-google-mail/issues/21,
  https://github.com/xippios/sdk-google-mail/issues/103)
