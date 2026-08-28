from __future__ import annotations

from dataclasses import dataclass
from datetime import (
    date,
    timedelta,
)
from pathlib import Path
from typing import Union

from PyQt5.QtCore import (
    QObject,
    pyqtSignal,
    pyqtSlot,
)

from repositories.mail_template_repository import (
    MailTemplate,
    MailTemplateRepository,
)
from services.mail_content_builder import (
    MailContentBuilder,
)


@dataclass(frozen=True)
class MailTemplatePreviewResult:
    """Dữ liệu trả về dialog Customize Email."""

    target_date: str
    template: MailTemplate
    alarm_count: int
    body_html: str


class MailTemplatePreviewWorker(QObject):
    """Tải template và Alarm ngoài UI thread."""

    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        database_path: Union[str, Path],
    ):
        super().__init__()

        self.database_path = Path(
            database_path
        )

    @pyqtSlot()
    def run(self) -> None:
        try:
            # Luôn lấy ngày hiện tại trừ đúng 1 ngày.
            target_date = (
                date.today()
                - timedelta(days=1)
            ).strftime("%Y%m%d")

            repository = MailTemplateRepository(
                self.database_path
            )

            template = (
                repository.get_template()
            )

            alarms = (
                repository.get_alarm_previews(
                    target_date
                )
            )

            body_html = (
                MailContentBuilder
                .build_alarm_body_html(
                    target_date=target_date,
                    alarms=alarms,
                )
            )

            self.succeeded.emit(
                MailTemplatePreviewResult(
                    target_date=target_date,
                    template=template,
                    alarm_count=len(alarms),
                    body_html=body_html,
                )
            )

        except Exception as error:
            self.failed.emit(
                str(error).strip()
                or "Không thể tạo Email Preview."
            )