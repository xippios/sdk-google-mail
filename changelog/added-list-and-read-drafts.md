- `list_drafts` lists an account's drafts a page at a time, with `next_page_token` for the
  next, and `get_draft` reads one draft, its id beside its message's decoded view, the HTML
  left out. The read server serves both, as `google_mail_list_drafts` and
  `google_mail_get_draft`. (https://github.com/xippios/sdk-google-mail/issues/7)
