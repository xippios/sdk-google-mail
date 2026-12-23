- `create_draft`, `update_draft` and `send_message` take `send_as_email`, one bare address
  that the mailbox sends as, its primary or an alias that `list_send_as` lists as
  `accepted`: the From carries that row's display name and address, and no signature. The
  preview reads the send-as list, 1 quota unit, in the place of the account's address, and
  the confirmed call reads it too. An update that names neither an original nor a sender
  keeps the From of its draft, and a preview shows From among the headers where the message
  or the stored draft carries one.
  (https://github.com/xippios/sdk-google-mail/issues/150,
  https://github.com/xippios/sdk-google-mail/issues/179)
