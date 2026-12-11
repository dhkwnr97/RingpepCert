"""Result files of one run: CSV/JSON tables, the chat summary and the HTML report.

Nothing in this package computes a result. It formats, orders and explains what the core
put into ``CaseResult``. ``jinja2`` is imported by ``report.html`` only.
"""

from __future__ import annotations
