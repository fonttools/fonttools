from collections import UserDict, UserList
from collections.abc import Sequence
import operator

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
        k = operator.index(k)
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

    def _compare(self, other, op):
        if not isinstance(other, (list, UserList)):
            return NotImplemented
        n, m = len(self), len(other)
        if self is other or (op is operator.eq and n != m):
            return op(n, m)
        # Iteration would treat an IndexError from a loader as end of input.
        for i in range(min(n, m)):
            a, b = self[i], other[i]
            if not (a is b or a == b):
                return False if op is operator.eq else op(a, b)
        return op(n, m)

    def __eq__(self, other):
        return self._compare(other, operator.eq)

    def __lt__(self, other):
        return self._compare(other, operator.lt)

    def __le__(self, other):
        return self._compare(other, operator.le)

    def __gt__(self, other):
        return self._compare(other, operator.gt)

    def __ge__(self, other):
        return self._compare(other, operator.ge)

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
