- `create_draft`, `update_draft` and `send_message` take `send_as_email`, one bare address
  that the mailbox sends as, its primary or an alias that `list_send_as` lists as
  `accepted`: the From carries that row's display name and address, and no signature. The
  preview reads the send-as list, 1 quota unit, in the place of the account's address, and
  the confirmed call reads it too, so a confirmed reply or update with a sender sends 3
  requests in 9 attempts at most, as each tool's description states, and a sender refused
  as empty or as not one bare address, or because the list lacks it or holds it as an alias
  not accepted, is told to choose from `list_send_as`, over MCP `google_mail_list_send_as`
  on the read server, while one that holds a line break is refused without the list. An
  update that names neither an original nor a sender keeps the From of its draft where that
  From names one address, else Gmail sets the account's address, and a preview shows From
  among the headers where the message or the stored draft carries one.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/150)
