- `create_draft`, `update_draft` and `send_message` take `html`, an HTML version beside the
  plain text, and `attachments`, files each with a `filename`, a `mime_type` and its `data` in
  base64. Their previews name each file with its type and size and say whether the message
  has a plain text and an HTML part. (https://github.com/xippios/sdk-google-mail/issues/23)
