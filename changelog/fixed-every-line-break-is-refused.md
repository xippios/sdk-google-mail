- A subject that holds a vertical tab, a form feed, U+001C to U+001E, U+0085, U+2028 or U+2029
  other than as its one last character, and an address whose display name holds U+0085, U+2028
  or U+2029 not after a space, or any of these characters after a space inside quotes, are
  refused before any request as a line break, where 0.3.0 raised a bare `ValueError`. An
  address that 0.3.0 refused as not one address for such a character, such as
  `eve@example.com` followed by a vertical tab, now names the line break in its refusal.
  (https://github.com/xippios/sdk-google-mail/pull/104,
  https://github.com/xippios/sdk-google-mail/issues/106)
