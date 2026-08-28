from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)


class FilterValueDialog(QDialog):
    """Dialog tìm kiếm và chọn nhiều Month hoặc Date."""

    def __init__(
        self,
        title: str,
        values: list[str],
        selected_values: set[str],
        parent=None,
    ):
        super().__init__(parent)

        self._values = list(values)
        self._updating_select_all = False

        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(330, 480)

        self._build_ui(selected_values)

    def _build_ui(
        self,
        selected_values: set[str],
    ) -> None:
        """Tạo dialog lọc tương tự giao diện trong ảnh."""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            14,
            14,
            14,
            14,
        )
        layout.setSpacing(10)

        title_label = QLabel(
            "Filter by value:"
        )

        title_label.setStyleSheet(
            "font-weight: 600; "
            "color: #0F172A;"
        )

        layout.addWidget(title_label)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Search"
        )
        self.search_edit.setFixedHeight(32)

        layout.addWidget(
            self.search_edit
        )

        self.select_all_checkbox = QCheckBox(
            "Select All"
        )
        self.select_all_checkbox.setTristate(
            True
        )

        layout.addWidget(
            self.select_all_checkbox
        )

        self.list_widget = QListWidget()

        self.list_widget.setAlternatingRowColors(
            True
        )

        for value in self._values:
            item = QListWidgetItem(value)

            item.setFlags(
                item.flags()
                | Qt.ItemIsUserCheckable
            )

            item.setCheckState(
                Qt.Checked
                if value in selected_values
                else Qt.Unchecked
            )

            self.list_widget.addItem(item)

        layout.addWidget(
            self.list_widget,
            1,
        )

        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)

        ok_button = QPushButton("OK")
        cancel_button = QPushButton("Cancel")

        ok_button.setFixedHeight(34)
        cancel_button.setFixedHeight(34)

        ok_button.setStyleSheet(
            """
            QPushButton {
                background-color: #1976D2;
                color: white;
                border: none;
                border-radius: 5px;
                font-weight: 600;
            }

            QPushButton:hover {
                background-color: #1565C0;
            }
            """
        )

        button_layout.addWidget(
            ok_button,
            1,
        )

        button_layout.addWidget(
            cancel_button,
            1,
        )

        layout.addLayout(button_layout)

        self.search_edit.textChanged.connect(
            self._apply_search
        )

        self.select_all_checkbox.stateChanged.connect(
            self._set_all_checked
        )

        self.list_widget.itemChanged.connect(
            self._update_select_all_state
        )

        ok_button.clicked.connect(
            self.accept
        )

        cancel_button.clicked.connect(
            self.reject
        )

        self._update_select_all_state()

        self.search_edit.setFocus()

    def selected_values(self) -> set[str]:
        """Trả các giá trị đang được tích chọn."""

        return {
            self.list_widget.item(index).text()
            for index in range(
                self.list_widget.count()
            )
            if (
                self.list_widget.item(
                    index
                ).checkState()
                == Qt.Checked
            )
        }

    def _apply_search(
        self,
        search_text: str,
    ) -> None:
        """Search không làm mất trạng thái checkbox."""

        normalized_search = (
            search_text.strip().lower()
        )

        for index in range(
            self.list_widget.count()
        ):
            item = self.list_widget.item(
                index
            )

            item.setHidden(
                normalized_search
                not in item.text().lower()
            )

    def _set_all_checked(
        self,
        state: int,
    ) -> None:
        """Chọn hoặc bỏ chọn toàn bộ giá trị."""

        if self._updating_select_all:
            return

        target_state = (
            Qt.Checked
            if state != Qt.Unchecked
            else Qt.Unchecked
        )

        self.list_widget.blockSignals(True)

        try:
            for index in range(
                self.list_widget.count()
            ):
                self.list_widget.item(
                    index
                ).setCheckState(
                    target_state
                )

        finally:
            self.list_widget.blockSignals(
                False
            )

        self._update_select_all_state()

    def _update_select_all_state(
        self,
        _item=None,
    ) -> None:
        """Đồng bộ Select All theo danh sách."""

        total_count = (
            self.list_widget.count()
        )

        checked_count = sum(
            1
            for index in range(total_count)
            if (
                self.list_widget.item(
                    index
                ).checkState()
                == Qt.Checked
            )
        )

        if checked_count == 0:
            state = Qt.Unchecked

        elif checked_count == total_count:
            state = Qt.Checked

        else:
            state = Qt.PartiallyChecked

        self._updating_select_all = True

        self.select_all_checkbox.blockSignals(
            True
        )

        try:
            self.select_all_checkbox.setCheckState(
                state
            )

        finally:
            self.select_all_checkbox.blockSignals(
                False
            )

            self._updating_select_all = False