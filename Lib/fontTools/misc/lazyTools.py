from collections import UserDict, UserList
from collections.abc import Sequence
from operator import index

__all__ = ["LazyDict", "LazyList"]


class LazyDict(UserDict):
    def __init__(self, data):
        super().__init__()
        self.data = data

    def __getitem__(self, k):
        v = self.data[k]
        if callable(v):
            v = v(k)
            self.data[k] = v
        return v


class LazyList(UserList):
    # UserList searches self.data directly, where unread items are still loaders.
    # Sequence goes through __getitem__, decoding only the entries it visits.
    __contains__ = Sequence.__contains__
    index = Sequence.index
    count = Sequence.count

    def __getitem__(self, k):
        if isinstance(k, slice):
            indices = range(*k.indices(len(self)))
            return [self[i] for i in indices]
        k = index(k)
        n = len(self)
        if k < 0:
            k += n
        if not 0 <= k < n:
            raise IndexError("list index out of range")
        v = self.data[k]
        if callable(v):
            v = v(k)
            self.data[k] = v
        return v

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, (list, UserList)):
            return NotImplemented
        if len(self) != len(other):
            return False
        # Iteration would treat an IndexError from a loader as end of input.
        for i in range(len(self)):
            a, b = self[i], other[i]
            if not (a is b or a == b):
                return False
        return True

    def __add__(self, other):
        if isinstance(other, LazyList):
            other = list(other)
        elif isinstance(other, list):
            pass
        else:
            return NotImplemented
        return list(self) + other

    def __radd__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return other + list(self)
