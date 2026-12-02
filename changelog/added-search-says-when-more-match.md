- `search_messages` says in `meta.notes` when Gmail named a next page: more messages match than
  were read, and `list_messages` (over MCP, `google_mail_list_messages`) pages through the ids of
  every match. A search that read every match carries no note. The text of `max_results` names
  Gmail's default, 100, and why the package's stays 20, one more request for each message shown.
  (https://github.com/xippios/sdk-google-mail/issues/77,
  https://github.com/xippios/sdk-core/issues/648)
