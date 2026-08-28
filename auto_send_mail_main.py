from __future__ import annotations

import argparse
import os
import sys
import traceback

from datetime import (
    datetime,
    timedelta,
)
from pathlib import Path

from database.schema import (
    initialize_database,
)
from repositories.auto_send_mail_scheduler_repository import (
    AutoSendMailSchedulerRepository,
)


def get_application_root() -> Path:
    """Lấy folder project hoặc folder chứa EXE."""

    if getattr(
        sys,
        "frozen",
        False,
    ):
        return (
            Path(sys.executable)
            .resolve()
            .parent
        )

    return (
        Path(__file__)
        .resolve()
        .parent
    )


def get_default_database_path() -> Path:
    """Lấy database mặc định."""

    configured_path = os.environ.get(
        "AGING_DB_PATH"
    )

    if configured_path:
        return Path(
            configured_path
        )

    return (
        get_application_root()
        / "database"
        / "aging_monitoring.db"
    )


def append_auto_send_log(
    level: str,
    message: str,
) -> None:
    """Ghi log kết quả gửi thành công hoặc lỗi."""

    log_folder = (
        get_application_root()
        / "log"
    )

    log_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    log_path = (
        log_folder
        / "auto_send_mail_log.txt"
    )

    timestamp = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    with log_path.open(
        "a",
        encoding="utf-8",
    ) as log_file:
        log_file.write(
            f"{timestamp} | "
            f"{level} | "
            f"{message}\n"
        )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Tự động gửi Slot Fail Alarm "
            "của ngày hôm trước."
        )
    )

    parser.add_argument(
        "--database",
        type=Path,
        default=get_default_database_path(),
    )

    return parser.parse_args()


def run_auto_send_mail(
    database_path: Path,
) -> int:
    initialize_database(
        database_path
    )

    scheduler_repository = (
        AutoSendMailSchedulerRepository(
            database_path
        )
    )

    config = (
        scheduler_repository.get_config()
    )

    # Chỉ file Task Scheduler kiểm tra Enable.
    # Nút Send Mail không gọi đoạn này.
    if not config.enabled:
        return 0

    now = datetime.now()

    configured_time = datetime.strptime(
        config.send_time,
        "%H:%M",
    ).time()

    # Chưa đến giờ thì thoát, không gửi.
    if now.time() < configured_time:
        return 0

    target_date = (
        now.date()
        - timedelta(days=1)
    ).strftime("%Y%m%d")

    # Chỉ import cơ chế gửi khi đã đến giờ.
    from services.mail_send_job_service import (
        MailSendJobService,
        NoMailToSendError,
    )

    try:
        result = MailSendJobService(
            database_path
        ).run(
            target_date=target_date
        )

    except NoMailToSendError:
        # Không có Alarm hoặc tất cả slot
        # đã được gửi trước đó.
        return 0

    append_auto_send_log(
        "SUCCESS",
        (
            f"Ngày Alarm: {result.target_date} | "
            f"Slot: {result.sent_slot_count} | "
            f"Receiver: {result.receiver_count} | "
            f"CC: {result.cc_count}"
        ),
    )

    return 0


def main() -> int:
    arguments = parse_arguments()

    try:
        return run_auto_send_mail(
            database_path=arguments.database
        )

    except Exception as error:
        error_message = str(
            error
        ).strip()

        if not error_message:
            error_message = (
                "Auto Send Mail thất bại."
            )

        append_auto_send_log(
            "ERROR",
            error_message,
        )

        append_auto_send_log(
            "TRACEBACK",
            traceback.format_exc().rstrip(),
        )

        return 1


if __name__ == "__main__":
    sys.exit(
        main()
    )