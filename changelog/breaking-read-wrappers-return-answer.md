- The six read wrappers under `api/`, `get_profile`, `labels_list`, `messages_list`,
  `messages_get`, `threads_get` and `messages_attachments_get`, return core's `Answer`, the
  model in `payload` beside `retrieved_at`, the time the client read it, where they returned
  the model: `(await api.get_profile(client)).payload.email_address`. The write wrappers return
  what they returned. (https://github.com/xippios/sdk-core/issues/479)
