- The fixture recorder takes an empty `subject` for an `update_draft` that names no original,
  which keeps the draft's subject, read and held to the live tests' marker first. A caller of
  the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/131)
