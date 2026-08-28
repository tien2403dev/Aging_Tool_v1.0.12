from __future__ import annotations

from pathlib import Path
from typing import Union

from PyQt5.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    Qt,
)
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ui.slot_fail_history_dialog import (
    SlotFailHistoryDialog,
)


class AlarmTableModel(QAbstractTableModel):
    """Model nhẹ cho bảng Slot Fail Alarm."""

    HEADERS = [
        "DATE",
        "EQP",
        "CHAMBER",
        "SLOT",
        "START DATETIME",
        "END DATETIME",
        "FAIL QTY",
        "SCRAP CODE",
        "MODEL",
        "LOTID",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def rowCount(
        self,
        parent=QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0

        return len(self.rows)

    def columnCount(
        self,
        parent=QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0

        return len(self.HEADERS)

    def data(
        self,
        index,
        role=Qt.DisplayRole,
    ):
        if not index.isValid():
            return None

        row = self.rows[index.row()]

        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter)

        if (
            role == Qt.BackgroundRole
            and row.fail_qty >= 3
        ):
            return QColor("#FEF2F2")

        if role != Qt.DisplayRole:
            return None

        values = (
            row.alarm_date,
            row.eqp,
            row.chamber,
            row.slot,
            row.start_datetime,
            row.end_datetime,
            row.fail_qty,
            row.scrap_codes,
            row.models,
            row.lotids,
        )

        return values[index.column()]

    def headerData(
        self,
        section,
        orientation,
        role=Qt.DisplayRole,
    ):
        if (
            role == Qt.DisplayRole
            and orientation == Qt.Horizontal
        ):
            return self.HEADERS[section]

        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter)

        return None

    def set_rows(self, rows) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def clear(self) -> None:
        self.set_rows([])

    def row_at(
        self,
        row_index: int,
    ):
        if 0 <= row_index < len(self.rows):
            return self.rows[row_index]

        return None


class AlarmTab(QWidget):
    """Hiển thị Slot Fail Alarm theo From và To."""

    def __init__(
        self,
        database_path: Union[str, Path],
        parent=None,
    ):
        super().__init__(parent)

        self.database_path = Path(
            database_path
        )

        self._history_dialog = None

        self._build_ui()

    def _build_ui(self) -> None:
        """Tạo tiêu đề và bảng Alarm."""

        layout = QVBoxLayout(self)

        layout.setContentsMargins(
            10,
            10,
            10,
            10,
        )

        layout.setSpacing(10)

        self.title_label = QLabel(
            "Danh sách slot fail từ 2 lần trong 1 ngày/ fail từ 2 lần liên tiếp trong nhiều ngày"
            #"Slot Fail Alarm"
        )

        self.title_label.setStyleSheet(
            """
            QLabel {
                color: #1E293B;
                font-size: 14px;
                font-weight: 600;
            }
            """
        )

        self.status_label = QLabel(
            "Chọn From, To và bấm Apply Filter."
        )

        self.status_label.setStyleSheet(
            """
            QLabel {
                color: #64748B;
                font-size: 12px;
            }
            """
        )

        self.table_model = AlarmTableModel(
            self
        )

        self.table = QTableView(self)

        self.table.setModel(
            self.table_model
        )

        self.table.setAlternatingRowColors(
            True
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectRows
        )

        self.table.setSelectionMode(
            QAbstractItemView.SingleSelection
        )

        self.table.setEditTriggers(
            QAbstractItemView.NoEditTriggers
        )

        self.table.setSortingEnabled(False)

        self.table.verticalHeader().setVisible(
            False
        )

        self.table.verticalHeader().setDefaultSectionSize(
            28
        )

        self.table.horizontalHeader().setFixedHeight(
            32
        )

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Fixed
        )

        widths = (
            92,
            95,
            80,
            60,
            155,
            155,
            80,
            180,
            150,
            240,
        )

        for column, width in enumerate(widths):
            self.table.setColumnWidth(
                column,
                width,
            )

        self.table.setStyleSheet(
            """
            QTableView {
                gridline-color: #CBD5E1;
                border: 1px solid #94A3B8;
                background-color: #FFFFFF;
                alternate-background-color: #F8FAFC;
                font-size: 12px;
            }

            QTableView::item:selected {
                color: #0F172A;
                background-color: #BFDBFE;
            }

            QHeaderView::section {
                color: #1E293B;
                background-color: #E2E8F0;
                border: none;
                border-right: 1px solid #CBD5E1;
                border-bottom: 1px solid #94A3B8;
                font-weight: 600;
            }
            """
        )

        # Click một dòng sẽ mở lịch sử.
        self.table.clicked.connect(
            self._open_slot_fail_history
        )

        layout.addWidget(
            self.title_label
        )

        layout.addWidget(
            self.status_label
        )

        layout.addWidget(
            self.table,
            1,
        )

    def set_loading(
        self,
        date_from: str,
        date_to: str,
    ) -> None:
        """Hiển thị trạng thái loading."""

        self.title_label.setText(
            "Danh sách slot fail từ 2 lần trong 1 ngày/ fail từ 2 lần liên tiếp trong nhiều ngày | "
            f"{date_from} - {date_to}"
        )

        self.status_label.setText(
            "Đang tải dữ liệu Alarm..."
        )

    def load_data(
        self,
        result,
    ) -> None:
        """Đổ dữ liệu vào bảng."""

        self.title_label.setText(
            "Danh sách slot fail từ 2 lần trong 1 ngày/ fail từ 2 lần liên tiếp trong nhiều ngày | "
            f"{result.date_from} - "
            f"{result.date_to}"
        )

        self.table_model.set_rows(
            result.rows
        )

        if result.rows:
            self.status_label.setText(
                "Tổng số alarm: "
                f"{len(result.rows):,}"
            )
        else:
            self.status_label.setText(
                "Không có Slot Fail Alarm "
                "trong khoảng đã chọn."
            )

    def show_error(
        self,
        error_message: str,
    ) -> None:
        """Xóa bảng và hiển thị lỗi."""

        self.table_model.clear()

        self.status_label.setText(
            "Không thể tải dữ liệu Alarm: "
            f"{error_message}"
        )

    def invalidate_cache(self) -> None:
        """Xóa bảng sau khi PRIME/Tier thay đổi."""

        self.table_model.clear()

        self.status_label.setText(
            "Dữ liệu đã thay đổi. "
            "Vui lòng bấm Apply Filter."
        )

    def _open_slot_fail_history(
        self,
        index: QModelIndex,
    ) -> None:
        """Mở toàn bộ lịch sử FAIL của slot."""

        alarm_row = self.table_model.row_at(
            index.row()
        )

        if alarm_row is None:
            return

        self._history_dialog = (
            SlotFailHistoryDialog(
                database_path=self.database_path,
                eqp=alarm_row.eqp,
                chamber=alarm_row.chamber,
                slot=alarm_row.slot,
                parent=self,
            )
        )

        self._history_dialog.exec_()

        self._history_dialog.deleteLater()
        self._history_dialog = None