- `create_draft`, `update_draft` and `send_message` refuse more than 500 recipients in To, Cc
  and Bcc together before any request, naming the count and Gmail's limit of 500 recipients
  per message, where the call sent them to Gmail as given.
  (https://github.com/xippios/sdk-google-mail/issues/30)
