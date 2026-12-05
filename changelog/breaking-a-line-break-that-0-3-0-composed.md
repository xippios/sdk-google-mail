- A subject whose one line break is its last character, a vertical tab, a form feed, U+001C to
  U+001E, U+0085, U+2028 or U+2029, is refused before any request, and so is an address in To,
  Cc or Bcc that 0.3.0 composed with one of these characters dropped. 0.3.0 sent such a subject
  with the character, and dropped it from an address where it followed a space outside quotes,
  or where U+0085, U+2028 or U+2029 stood right after its `@`, inside its domain, at its end or
  before its closing `>`. Examples are `eve@example.com` followed by U+2028, and
  `Eve <eve@example.com>` with a space and U+2028 after `Eve`.
  (https://github.com/xippios/sdk-google-mail/issues/98,
  https://github.com/xippios/sdk-google-mail/pull/104,
  https://github.com/xippios/sdk-google-mail/issues/106)
