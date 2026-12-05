- The fixture recorder records `get_label`, `create_label`, `update_label` and `delete_label`,
  a label's `color` given as a JSON object. It makes or renames only a label whose name
  carries the live tests' marker, and changes or deletes only such a label, read first. A
  caller of the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/22)
