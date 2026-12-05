"""Wrap outside text (clipboard, files, web) so the model treats it as data.

The closing tag can't be forged from inside: any tag-like text is defanged.
"""

import re

_TAG = re.compile(r"<\s*/?\s*untrusted_data[^>]*>", re.IGNORECASE)


def wrap_untrusted(source: str, text: str) -> str:
    src = re.sub(r"[^A-Za-z0-9 _.-]", "", source)[:40]
    body = _TAG.sub("[tag removed]", text)
    return f'<untrusted_data source="{src}">\n{body}\n</untrusted_data>'
