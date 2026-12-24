"""The history as the window shows it."""
from __future__ import annotations

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal


class Rows(QAbstractListModel):
    """A list in which only what changed is built again. Given a plain list, the page builds every row from scratch after each dictation,
    which takes longer than the dictation itself, and forgets the row someone was editing."""
    countChanged = Signal()

    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []

    count = Property(int, lambda s: len(s.rows), notify=countChanged)

    def roleNames(self) -> dict:
        return {Qt.ItemDataRole.UserRole: QByteArray(b"modelData")}

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.UserRole):
        return self.rows[index.row()] if role == Qt.ItemDataRole.UserRole and 0 <= index.row() < len(self.rows) else None

    def show(self, rows: list[dict]) -> None:
        """Turn the list into this one. Rows are known by their id, and those that stay keep their order."""
        ids, before = {r["id"] for r in rows}, len(self.rows)
        for i in reversed(range(len(self.rows))):
            if self.rows[i]["id"] not in ids:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.rows[i]
                self.endRemoveRows()
        for i, r in enumerate(rows):
            if i == len(self.rows) or self.rows[i]["id"] != r["id"]:
                self.beginInsertRows(QModelIndex(), i, i)
                self.rows.insert(i, r)
                self.endInsertRows()
            elif self.rows[i] != r:
                self.rows[i] = r
                self.dataChanged.emit(self.index(i), self.index(i))
        if len(self.rows) != before:
            self.countChanged.emit()
