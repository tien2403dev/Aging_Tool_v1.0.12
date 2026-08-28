from __future__ import annotations

from dataclasses import dataclass
from datetime import (
    date,
    datetime,
    timedelta,
)
from pathlib import Path
from typing import Union

from repositories.mail_configuration_repository import (
    MailConfigurationRepository,
)
from repositories.mail_send_repository import (
    MailSendRepository,
)
from repositories.mail_template_repository import (
    MailTemplateRepository,
)
from services.mail_content_builder import (
    MailContentBuilder,
)
from services.mail_service import MailService


class NoMailToSendError(Exception):
    """Không có Alarm mới cần gửi."""


@dataclass(frozen=True)
class MailSendJobResult:
    """Kết quả của một lần gửi mail."""

    target_date: str
    sent_slot_count: int
    receiver_count: int
    cc_count: int


class MailSendJobService:
    """
    Cơ chế gửi chung cho nút Send Mail
    và scheduled task.
    """

    def __init__(
        self,
        database_path: Union[str, Path],
    ):
        self.database_path = Path(
            database_path
        )

    def run(
        self,
        target_date: str | None = None,
    ) -> MailSendJobResult:
        """
        Gửi các slot chưa gửi của target_date.

        Nếu không truyền target_date thì luôn lấy
        ngày hiện tại trừ một ngày.
        """

        if target_date is None:
            target_date = (
                date.today()
                - timedelta(days=1)
            ).strftime("%Y%m%d")

        self._validate_target_date(
            target_date
        )

        mail_service = MailService()

        send_repository = MailSendRepository(
            self.database_path
        )

        lock_token = None

        try:
            # Chặn nút gửi tay và task gửi đồng thời.
            lock_token = (
                send_repository
                .acquire_send_lock()
            )

            config_repository = (
                MailConfigurationRepository(
                    self.database_path
                )
            )

            sender = (
                config_repository
                .get_enabled_sender()
            )

            if sender is None:
                raise ValueError(
                    (
                        "Chưa có Sender nào "
                        "được Enable."
                    )
                )

            if not sender.password:
                raise ValueError(
                    (
                        "Sender đang Enable "
                        "chưa có mật khẩu."
                    )
                )

            recipients = (
                config_repository
                .get_recipients()
            )

            receivers = [
                (
                    recipient.user_id,
                    recipient.display_name,
                )
                for recipient in recipients
                if (
                    recipient.recipient_type
                    == "RECEIVER"
                )
            ]

            cc_receivers = [
                (
                    recipient.user_id,
                    recipient.display_name,
                )
                for recipient in recipients
                if (
                    recipient.recipient_type
                    == "CC"
                )
            ]

            if not receivers:
                raise ValueError(
                    (
                        "Chưa có người nhận "
                        "loại Receiver."
                    )
                )

            template_repository = (
                MailTemplateRepository(
                    self.database_path
                )
            )

            template = (
                template_repository
                .get_template()
            )

            alarms = (
                template_repository
                .get_alarm_previews(
                    target_date
                )
            )

            if not alarms:
                raise NoMailToSendError(
                    (
                        "Không có Slot Fail Alarm "
                        "của ngày "
                        f"{self._format_date(target_date)}."
                    )
                )

            unsent_alarms = (
                send_repository
                .filter_unsent_alarms(
                    target_date=target_date,
                    alarms=alarms,
                )
            )

            if not unsent_alarms:
                raise NoMailToSendError(
                    (
                        "Tất cả Slot Fail Alarm "
                        "của ngày "
                        f"{self._format_date(target_date)} "
                        "đã được gửi trước đó."
                    )
                )

            html = (
                MailContentBuilder
                .build_alarm_body_html(
                    target_date=target_date,
                    alarms=unsent_alarms,
                    heading=template.heading,
                    closing=template.closing,
                )
            )

            text = (
                MailContentBuilder
                .build_alarm_body_text(
                    target_date=target_date,
                    alarms=unsent_alarms,
                    heading=template.heading,
                    closing=template.closing,
                )
            )

            login_success, login_detail = (
                mail_service.login(
                    user_id=sender.user_id,
                    password=sender.password,
                )
            )

            if not login_success:
                raise RuntimeError(
                    str(login_detail)
                )

            send_success, send_detail = (
                mail_service.send_mail(
                    receivers=receivers,
                    cc_receivers=cc_receivers,
                    subject=template.subject,
                    html=html,
                    text=text,
                )
            )

            if not send_success:
                raise RuntimeError(
                    str(send_detail)
                )

            if mail_service.user_info is None:
                raise RuntimeError(
                    (
                        "Không có thông tin Sender "
                        "sau khi đăng nhập."
                    )
                )

            sender_name = (
                mail_service.user_info.name_vn
                or mail_service.user_info.name_en
                or sender.display_name
            )

            sender_snapshot = (
                self._format_person(
                    mail_service.user_info.user_id,
                    sender_name,
                )
            )

            receiver_snapshot = ", ".join(
                self._format_person(
                    user_id,
                    display_name,
                )
                for (
                    user_id,
                    display_name,
                ) in receivers
            )

            cc_snapshot = ", ".join(
                self._format_person(
                    user_id,
                    display_name,
                )
                for (
                    user_id,
                    display_name,
                ) in cc_receivers
            )

            # Mail History và danh sách slot
            # được lưu cùng một transaction.
            send_repository.record_successful_mail(
                target_date=target_date,
                alarms=unsent_alarms,
                sender=sender_snapshot,
                receivers=receiver_snapshot,
                cc=cc_snapshot,
                subject=template.subject,
                html_content=html,
            )

            sent_slot_count = len(
                {
                    (
                        alarm.eqp,
                        alarm.slot,
                    )
                    for alarm in unsent_alarms
                }
            )

            return MailSendJobResult(
                target_date=target_date,
                sent_slot_count=sent_slot_count,
                receiver_count=len(receivers),
                cc_count=len(cc_receivers),
            )

        finally:
            mail_service.clear_session()

            if lock_token is not None:
                try:
                    send_repository.release_send_lock(
                        lock_token
                    )

                except Exception:
                    # Lock tự hết hạn sau 5 phút.
                    pass

    @staticmethod
    def _format_person(
        user_id: str,
        display_name: str,
    ) -> str:
        user_id = str(
            user_id or ""
        ).strip()

        display_name = str(
            display_name or ""
        ).strip()

        if display_name:
            return (
                f"{display_name}"
                f"({user_id})"
            )

        return user_id

    @staticmethod
    def _format_date(
        value: str,
    ) -> str:
        return (
            f"{value[6:8]}/"
            f"{value[4:6]}/"
            f"{value[0:4]}"
        )

    @staticmethod
    def _validate_target_date(
        value: str,
    ) -> None:
        try:
            parsed = datetime.strptime(
                value,
                "%Y%m%d",
            )

            if (
                parsed.strftime("%Y%m%d")
                != value
            ):
                raise ValueError

        except ValueError as error:
            raise ValueError(
                (
                    "Ngày gửi mail phải có "
                    "dạng yyyyMMdd."
                )
            ) from error