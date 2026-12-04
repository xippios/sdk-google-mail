- An address in To, Cc or Bcc that holds U+0085, U+2028 or U+2029 outside its display name,
  such as `eve@example.com` followed by U+2028, is refused before any request as a line break.
  0.3.0 composed some of these with the character dropped and refused the others as not one
  address. (https://github.com/xippios/sdk-google-mail/issues/98,
  https://github.com/xippios/sdk-google-mail/pull/104)
