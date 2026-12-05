- `create_label` makes a label, `update_label` changes the fields of one that it is given,
  over `labels.patch`, and `delete_label` deletes one, each a preview unless called with
  `confirm=True`, as the write server's `google_mail_create_label`,
  `google_mail_update_label` and `google_mail_delete_label`. The previews of a change and a
  deletion read the label as `get_label` does, show it and refuse an id that names no label.
  (https://github.com/xippios/sdk-google-mail/issues/22)
