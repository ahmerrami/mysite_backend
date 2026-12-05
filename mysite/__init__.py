"""
mysite package.

Contains a compatibility shim required when running Django < 6.0 on
Python 3.14+ (Django ticket #35844).
"""

from copy import copy

from django.template.context import BaseContext


def _basecontext_copy(self):
    """Shallow-copy a template BaseContext.

    Backport of Django's fix for #35844 (commit 8d7b1423f8).

    Before Python 3.14, ``copy(super())`` returned a copy of the wrapped
    instance, which Django's original ``BaseContext.__copy__`` relied on.
    On Python 3.14+, ``copy(super())`` returns the ``super`` object itself,
    so the subsequent ``duplicate.dicts = ...`` assignment raised
    AttributeError. Remove this shim once Django is upgraded to >= 6.0 or
    Python is pinned to <= 3.12.
    """
    duplicate = BaseContext()
    duplicate.__class__ = self.__class__
    duplicate.__dict__ = copy(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate


BaseContext.__copy__ = _basecontext_copy