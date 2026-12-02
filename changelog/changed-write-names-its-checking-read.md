- Each write tool's description names the read that shows whether a failed write was
  applied: `google_mail_list_messages` with the label `DRAFT` for a draft stored or deleted,
  `google_mail_search_messages` with `in:sent` for a message sent, and
  `google_mail_get_message` for labels changed and a message trashed. Those of `create_draft`
  and `send_message` state what a reply sends at most, its preview 1 request in 4 attempts
  and the confirmed call 2 in 5. (https://github.com/xippios/sdk-core/issues/480)
