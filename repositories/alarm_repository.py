from __future__ import annotations

import sqlite3

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Union

from database.connection import create_connection


@dataclass(frozen=True)
class SlotFailAlarmRow:
    """Một dòng hiển thị trong bảng Slot Fail Alarm."""

    alarm_date: str
    eqp: str
    chamber: int
    slot: int
    start_datetime: str
    end_datetime: str
    fail_qty: int
    scrap_codes: str
    models: str
    lotids: str


@dataclass(frozen=True)
class SlotFailAlarmResult:
    """Kết quả query của tab Alarm."""

    date_from: str
    date_to: str
    rows: list[SlotFailAlarmRow]


@dataclass(frozen=True)
class SlotFailHistoryRow:
    """Một dòng FAIL trong lịch sử của một slot."""

    date: str
    time: str
    model: str
    lotid: str
    scrap: str
    fail_qty: int


@dataclass(frozen=True)
class SlotFailHistoryResult:
    """Kết quả lịch sử FAIL của một slot."""

    eqp: str
    chamber: int
    slot: int
    rows: list[SlotFailHistoryRow]


class AlarmRepository:
    """Tạo và truy vấn Slot Fail Alarm từ prime_data."""

    INSERT_BATCH_SIZE = 1_000
    DATE_BATCH_SIZE = 500

    def __init__(
        self,
        database_path: Union[str, Path] | None = None,
    ):
        self.database_path = (
            Path(database_path)
            if database_path is not None
            else None
        )

    @staticmethod
    def prepare_affected_slots_for_prime_replace(
        connection: sqlite3.Connection,
    ) -> None:
        """
        Lưu các slot bị tác động bởi dữ liệu PRIME cũ và staging.

        Phải chạy sau khi temp_prime_delete_ids được tạo
        và trước khi dữ liệu PRIME cũ bị xóa.
        """

        AlarmRepository._reset_affected_slot_table(
            connection
        )

        # Slot có trong dữ liệu cũ chuẩn bị bị xóa.
        connection.execute(
            """
            INSERT OR IGNORE INTO temp_alarm_affected_slot (
                eqp,
                chamber,
                slot
            )
            SELECT DISTINCT
                prime.EQP,
                prime.Chamber,
                prime.Slot
            FROM prime_data AS prime
            INNER JOIN temp_prime_delete_ids AS deleted
                ON deleted.id = prime.id
            """
        )

        # Slot có trong dữ liệu staging chuẩn bị insert.
        connection.execute(
            """
            INSERT OR IGNORE INTO temp_alarm_affected_slot (
                eqp,
                chamber,
                slot
            )
            SELECT DISTINCT
                stage.EQP,
                stage.Chamber,
                stage.Slot
            FROM staging_prime.staging_prime_data AS stage
            """
        )

    @staticmethod
    def prepare_affected_slots_for_dates(
        connection: sqlite3.Connection,
        business_dates: Iterable[str],
    ) -> None:
        """Lưu các slot có PRIME thuộc những ngày vừa đổi Tier."""

        dates = sorted(set(business_dates))

        AlarmRepository._reset_affected_slot_table(
            connection
        )

        if not dates:
            return

        for start_index in range(
            0,
            len(dates),
            AlarmRepository.DATE_BATCH_SIZE,
        ):
            date_batch = dates[
                start_index:
                start_index
                + AlarmRepository.DATE_BATCH_SIZE
            ]

            placeholders = ", ".join(
                "?" for _ in date_batch
            )

            connection.execute(
                f"""
                INSERT OR IGNORE INTO temp_alarm_affected_slot (
                    eqp,
                    chamber,
                    slot
                )
                SELECT DISTINCT
                    EQP,
                    Chamber,
                    Slot
                FROM prime_data
                WHERE DATE IN ({placeholders})
                """,
                date_batch,
            )

    @staticmethod
    def _reset_affected_slot_table(
        connection: sqlite3.Connection,
    ) -> None:
        """Tạo lại bảng TEMP chứa khóa slot cần tính alarm."""

        connection.execute(
            """
            DROP TABLE IF EXISTS temp_alarm_affected_slot
            """
        )

        connection.execute(
            """
            CREATE TEMP TABLE temp_alarm_affected_slot (
                eqp TEXT NOT NULL,
                chamber INTEGER NOT NULL,
                slot INTEGER NOT NULL,

                PRIMARY KEY (
                    eqp,
                    chamber,
                    slot
                )
            ) WITHOUT ROWID
            """
        )

    def rebuild_affected_slots(
        self,
        connection: sqlite3.Connection,
    ) -> int:
        """
        Tính lại toàn bộ alarm của đúng các slot bị ảnh hưởng.

        Tier NULL và Tier 2 bị loại trước khi xác định
        thứ tự chạy.

        Dữ liệu được đọc tuần tự theo từng slot, không
        tải toàn bộ bảng prime_data vào RAM.
        """

        # Chỉ xóa alarm của slot bị thay đổi.
        connection.execute(
            """
            DELETE FROM slot_fail_alarm
            WHERE EXISTS (
                SELECT 1
                FROM temp_alarm_affected_slot AS affected
                WHERE affected.eqp = slot_fail_alarm.eqp
                  AND affected.chamber = slot_fail_alarm.chamber
                  AND affected.slot = slot_fail_alarm.slot
            )
            """
        )

        cursor = connection.execute(
            """
            SELECT
                prime.id,
                prime.DATE,
                prime.TIME,
                prime.RESULT,
                prime.SCRAPCODE,
                prime.MODEL,
                prime.LOTNO,
                prime.QTY,
                prime.EQP,
                prime.Chamber,
                prime.Slot

            FROM temp_alarm_affected_slot AS affected

            CROSS JOIN prime_data AS prime
                INDEXED BY idx_prime_alarm_event_order

                ON prime.EQP = affected.eqp
               AND prime.Chamber = affected.chamber
               AND prime.Slot = affected.slot

            WHERE prime.TIER IS NOT NULL
              AND prime.TIER <> '2'

            ORDER BY
                affected.eqp,
                affected.chamber,
                affected.slot,
                prime.DATE,
                prime.TIME,
                prime.id
            """
        )

        current_slot = None
        slot_events: list[sqlite3.Row] = []
        insert_rows: list[tuple] = []
        inserted_count = 0

        for row in cursor:
            slot_key = (
                str(row["EQP"]),
                int(row["Chamber"]),
                int(row["Slot"]),
            )

            if (
                current_slot is not None
                and slot_key != current_slot
            ):
                insert_rows.extend(
                    self._build_slot_alarms(
                        slot_events
                    )
                )

                inserted_count += (
                    self._flush_insert_rows(
                        connection=connection,
                        insert_rows=insert_rows,
                        force=False,
                    )
                )

                slot_events = []

            current_slot = slot_key
            slot_events.append(row)

        if slot_events:
            insert_rows.extend(
                self._build_slot_alarms(
                    slot_events
                )
            )

        inserted_count += self._flush_insert_rows(
            connection=connection,
            insert_rows=insert_rows,
            force=True,
        )

        return inserted_count

    def _flush_insert_rows(
        self,
        connection: sqlite3.Connection,
        insert_rows: list[tuple],
        force: bool,
    ) -> int:
        """Insert alarm theo batch."""

        if not insert_rows:
            return 0

        if (
            not force
            and len(insert_rows)
            < self.INSERT_BATCH_SIZE
        ):
            return 0

        connection.executemany(
            """
            INSERT INTO slot_fail_alarm (
                alarm_date,
                eqp,
                chamber,
                slot,
                start_prime_id,
                end_prime_id,
                start_datetime,
                end_datetime,
                fail_qty,
                scrap_codes,
                models,
                lotids
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            insert_rows,
        )

        inserted_count = len(insert_rows)
        insert_rows.clear()

        return inserted_count

    @staticmethod
    def _build_slot_alarms(
        events: list[sqlite3.Row],
    ) -> list[tuple]:
        """
        Nối hai dòng FAIL nếu thỏa một trong hai điều kiện:

        1. Hai lần chạy hợp lệ liền nhau đều FAIL.
        2. Hai FAIL cùng ngày, kể cả có PASS xen giữa.

        Các nhóm được hợp nhất nên không tạo alarm trùng.
        """

        parent: list[int] = []
        fail_events: list[sqlite3.Row] = []

        first_fail_node_by_date: dict[str, int] = {}

        previous_event_fail_node: int | None = None

        def find(node: int) -> int:
            while parent[node] != node:
                parent[node] = parent[
                    parent[node]
                ]

                node = parent[node]

            return node

        def union(
            left: int,
            right: int,
        ) -> None:
            left_root = find(left)
            right_root = find(right)

            if left_root != right_root:
                parent[right_root] = left_root

        for event in events:
            if event["RESULT"] != "FAIL":
                previous_event_fail_node = None
                continue

            node = len(fail_events)

            fail_events.append(event)
            parent.append(node)

            # Điều kiện FAIL liên tiếp.
            if previous_event_fail_node is not None:
                union(
                    previous_event_fail_node,
                    node,
                )

            event_date = str(
                event["DATE"]
            )

            first_same_day_node = (
                first_fail_node_by_date.get(
                    event_date
                )
            )

            # Điều kiện có từ hai FAIL trong cùng ngày.
            if first_same_day_node is None:
                first_fail_node_by_date[
                    event_date
                ] = node
            else:
                union(
                    first_same_day_node,
                    node,
                )

            previous_event_fail_node = node

        grouped_events: dict[
            int,
            list[sqlite3.Row],
        ] = {}

        for node, event in enumerate(
            fail_events
        ):
            grouped_events.setdefault(
                find(node),
                [],
            ).append(event)

        alarm_rows: list[tuple] = []

        for group in grouped_events.values():
            # Điều kiện dựa trên số lần FAIL,
            # không dựa trên QTY của một dòng.
            if len(group) < 2:
                continue

            start_event = group[0]
            end_event = group[-1]

            alarm_rows.append(
                (
                    str(end_event["DATE"]),
                    str(end_event["EQP"]),
                    int(end_event["Chamber"]),
                    int(end_event["Slot"]),
                    int(start_event["id"]),
                    int(end_event["id"]),
                    (
                        f'{start_event["DATE"]} '
                        f'{start_event["TIME"]}'
                    ),
                    (
                        f'{end_event["DATE"]} '
                        f'{end_event["TIME"]}'
                    ),
                    sum(
                        int(row["QTY"] or 0)
                        for row in group
                    ),
                    AlarmRepository._join_unique(
                        row["SCRAPCODE"]
                        for row in group
                    ),
                    AlarmRepository._join_unique(
                        row["MODEL"]
                        for row in group
                    ),
                    AlarmRepository._join_unique(
                        row["LOTNO"]
                        for row in group
                    ),
                )
            )

        return alarm_rows

    @staticmethod
    def _join_unique(
        values: Iterable[object],
    ) -> str:
        """
        Nối giá trị khác rỗng, không lặp
        và giữ thứ tự xuất hiện.
        """

        seen: set[str] = set()
        result: list[str] = []

        for value in values:
            normalized = str(
                value or ""
            ).strip()

            if (
                not normalized
                or normalized in seen
            ):
                continue

            seen.add(normalized)
            result.append(normalized)

        return ", ".join(result)

    def get_alarm_rows(
        self,
        date_from: str,
        date_to: str,
    ) -> SlotFailAlarmResult:
        """Lấy bảng alarm theo ngày kết thúc của alarm."""

        connection = self._create_read_connection()

        try:
            rows = connection.execute(
                """
                SELECT
                    alarm_date,
                    eqp,
                    chamber,
                    slot,
                    start_datetime,
                    end_datetime,
                    fail_qty,
                    scrap_codes,
                    models,
                    lotids

                FROM slot_fail_alarm

                WHERE alarm_date BETWEEN ? AND ?

                ORDER BY
                    alarm_date DESC,
                    end_datetime DESC,
                    eqp,
                    chamber,
                    slot
                """,
                (
                    date_from,
                    date_to,
                ),
            ).fetchall()

        finally:
            connection.close()

        return SlotFailAlarmResult(
            date_from=date_from,
            date_to=date_to,
            rows=[
                SlotFailAlarmRow(
                    alarm_date=str(
                        row["alarm_date"]
                    ),
                    eqp=str(row["eqp"]),
                    chamber=int(row["chamber"]),
                    slot=int(row["slot"]),
                    start_datetime=str(
                        row["start_datetime"]
                    ),
                    end_datetime=str(
                        row["end_datetime"]
                    ),
                    fail_qty=int(
                        row["fail_qty"]
                    ),
                    scrap_codes=str(
                        row["scrap_codes"] or ""
                    ),
                    models=str(
                        row["models"] or ""
                    ),
                    lotids=str(
                        row["lotids"] or ""
                    ),
                )
                for row in rows
            ],
        )

    def get_slot_fail_history(
        self,
        eqp: str,
        chamber: int,
        slot: int,
    ) -> SlotFailHistoryResult:
        """
        Lấy toàn bộ FAIL Tier khác 2/NULL
        của một slot.
        """

        connection = self._create_read_connection()

        try:
            rows = connection.execute(
                """
                SELECT
                    DATE,
                    TIME,
                    MODEL,
                    LOTNO,
                    SCRAPCODE,
                    QTY

                FROM prime_data

                WHERE EQP = ?
                  AND Chamber = ?
                  AND Slot = ?
                  AND RESULT = 'FAIL'
                  AND TIER IS NOT NULL
                  AND TIER <> '2'

                ORDER BY
                    DATE DESC,
                    TIME DESC,
                    id DESC
                """,
                (
                    eqp,
                    chamber,
                    slot,
                ),
            ).fetchall()

        finally:
            connection.close()

        return SlotFailHistoryResult(
            eqp=eqp,
            chamber=chamber,
            slot=slot,
            rows=[
                SlotFailHistoryRow(
                    date=str(row["DATE"]),
                    time=str(row["TIME"]),
                    model=str(
                        row["MODEL"] or ""
                    ),
                    lotid=str(
                        row["LOTNO"] or ""
                    ),
                    scrap=str(
                        row["SCRAPCODE"] or ""
                    ),
                    fail_qty=int(
                        row["QTY"] or 0
                    ),
                )
                for row in rows
            ],
        )

    def _create_read_connection(
        self,
    ) -> sqlite3.Connection:
        """Tạo connection cho truy vấn worker."""

        if self.database_path is None:
            raise ValueError(
                "database_path chưa được cấu hình."
            )

        return create_connection(
            self.database_path
        )