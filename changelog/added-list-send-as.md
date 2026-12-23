- `list_send_as` (over MCP `google_mail_list_send_as`) lists the addresses that a mailbox
  sends as, its primary and each send-as alias, one row each with upstream's fields: the
  display name, the reply-to address, whether it is the primary and the default, an alias's
  verification status, its signature and its SMTP relay without the relay's username and
  password. One request of 1 quota unit, under either scope set.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/176)
