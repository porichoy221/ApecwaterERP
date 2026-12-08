""""Print all" for long lists.

A list page opened with ?print=1 shows every row on one page (no "Next
page") and the browser opens its print window (static/js/shell.js).
"""


class PrintAllMixin:
    """Add to a ListView that has paginate_by."""

    def is_print_all(self):
        return self.request.GET.get('print') == '1'

    def get_paginate_by(self, queryset):
        if self.is_print_all():
            return None
        return super().get_paginate_by(queryset)
