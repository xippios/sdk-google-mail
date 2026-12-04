- The fixture recorder records `list_drafts`, `get_draft`, `update_draft` and `send_draft`.
  It changes, sends or deletes only a draft whose subject carries the live tests' marker,
  read first, and sends one only to the demo account's own address. A caller of the package
  sees no change. (https://github.com/xippios/sdk-google-mail/issues/21)
