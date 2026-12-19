- `list_messages` and `search_messages` with `label_ids` and an answer without messages read
  the account's labels once more, one `labels.list` of 1 quota unit, and refuse a label id that
  no label has, naming it and `list_labels`, where 0.4.0 answered Gmail's empty list. A label
  that stands and holds no such message still answers the empty list, and no label is looked
  up by its name. Each tool's description names that read, and that of `list_messages` the
  most that one call sends, 2 requests in 8 attempts, retries counted.
  (https://github.com/xippios/sdk-google-mail/issues/127,
  https://github.com/xippios/sdk-google-mail/issues/152)
