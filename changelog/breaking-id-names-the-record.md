- `get_message`, `get_thread`, `delete_draft`, `modify_message` and `trash_message` take the
  record they act on as `id`, upstream's own name, where they took `message_id`, `thread_id`
  and `draft_id`, in Python, over MCP and over HTTP, and no alias keeps the old names. A
  write's refusal of an id says which record's it is, `id is a draft's id, e.g.
  'r-1234567890123456789', not ''`. (sdk-core ADR-0061, https://github.com/xippios/sdk-core/issues/474)
