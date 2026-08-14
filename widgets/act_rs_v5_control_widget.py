from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class ActRsV5ControlWidget(QWidget):
    """Compact manual ACT-RS-V5 diagnostic/control panel."""

    command_requested = pyqtSignal(dict)
    status_requested = pyqtSignal(dict)
    detect_requested = pyqtSignal(dict)

    def __init__(
        self,
        default_slave_id: int = 1,
        parent=None,
    ):
        super().__init__(parent)

        self.slave_id_spin = QSpinBox()
        self.slave_id_spin.setRange(1, 247)
        self.slave_id_spin.setValue(default_slave_id)
        self.slave_id_spin.setMaximumWidth(80)

        self.actuator_kind_combo = QComboBox()
        self.actuator_kind_combo.addItem("Switch", "SWITCH")
        self.actuator_kind_combo.addItem("Open / Close", "OPEN_CLOSE")
        self.actuator_kind_combo.setMaximumWidth(150)

        self.channel_spin = QSpinBox()
        self.channel_spin.setRange(1, 16)
        self.channel_spin.setValue(3)
        self.channel_spin.setMaximumWidth(75)

        self.command_combo = QComboBox()
        self.command_combo.setMaximumWidth(150)

        self.runtime_edit = QLineEdit("0")
        self.runtime_edit.setPlaceholderText("seconds")
        self.runtime_edit.setMaxLength(10)
        self.runtime_edit.setMaximumWidth(100)

        self.address_label = QLabel()
        self.values_label = QLabel()
        self.result_label = QLabel("Result: -")
        self.result_label.setWordWrap(True)

        self.send_button = QPushButton("Send Command")
        self.read_status_button = QPushButton("Read Status")
        self.detect_button = QPushButton("Detect Channels")

        self._build_ui()
        self._connect_signals()
        self._update_command_options()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)

        panel_font = self.font()
        panel_font.setPointSize(10)
        panel_font.setWeight(QFont.DemiBold)
        self.setFont(panel_font)

        self.setStyleSheet("""
            ActRsV5ControlWidget {
                border: 1px solid #b8c4ce;
                border-radius: 5px;
                background-color: #f8f9fa;
            }

            QLabel {
                color: #202020;
                border: none;
            }

            QSpinBox,
            QComboBox,
            QLineEdit {
                color: #202020;
                background-color: #ffffff;
                border: 1px solid #aeb8c2;
                border-radius: 3px;
                padding: 2px 4px;
                min-height: 24px;
            }

            QSpinBox:disabled,
            QComboBox:disabled,
            QLineEdit:disabled {
                color: #888888;
                background-color: #eeeeee;
            }

            QPushButton {
                color: #ffffff;
                background-color: #0066cc;
                border: 1px solid #3388dd;
                border-radius: 3px;
                min-height: 28px;
                padding: 2px 9px;
            }

            QPushButton:hover {
                background-color: #1478d4;
            }

            QPushButton:pressed {
                background-color: #0054a8;
            }
        """)

        first_row = QHBoxLayout()
        first_row.setSpacing(6)

        title = QLabel("ACT-RS-V5 Manual Control")
        title.setStyleSheet(
            "color: #0066cc;"
        )
        first_row.addWidget(title)
        first_row.addSpacing(8)
        first_row.addWidget(QLabel("Slave ID:"))
        first_row.addWidget(self.slave_id_spin)
        first_row.addWidget(QLabel("Type:"))
        first_row.addWidget(self.actuator_kind_combo)
        first_row.addWidget(QLabel("Channel:"))
        first_row.addWidget(self.channel_spin)
        first_row.addWidget(QLabel("Command:"))
        first_row.addWidget(self.command_combo)
        first_row.addWidget(QLabel("Runtime (s):"))
        first_row.addWidget(self.runtime_edit)
        first_row.addStretch(1)
        layout.addLayout(first_row)

        second_row = QHBoxLayout()
        second_row.setSpacing(6)
        second_row.addWidget(self.address_label)
        second_row.addSpacing(12)
        second_row.addWidget(self.values_label)
        second_row.addSpacing(10)
        second_row.addWidget(self.send_button)
        second_row.addWidget(self.read_status_button)
        second_row.addWidget(self.detect_button)
        second_row.addStretch(1)
        layout.addLayout(second_row)

        self.result_label.setStyleSheet(
            "color: #333333; background-color: #eef3f7; "
            "border: 1px solid #d0d8df; border-radius: 3px; padding: 3px 6px;"
        )
        self.result_label.setMinimumHeight(24)
        layout.addWidget(self.result_label)

    def _connect_signals(self):
        self.actuator_kind_combo.currentIndexChanged.connect(
            self._update_command_options
        )
        self.channel_spin.valueChanged.connect(self._update_preview)
        self.command_combo.currentIndexChanged.connect(
            self._on_command_changed
        )
        self.runtime_edit.textChanged.connect(self._update_preview)
        self.send_button.clicked.connect(self._send_command)
        self.read_status_button.clicked.connect(self._read_status)
        self.detect_button.clicked.connect(self._detect_channels)

    def _update_command_options(self):
        actuator_kind = self.actuator_kind_combo.currentData()

        self.command_combo.blockSignals(True)
        self.command_combo.clear()

        if actuator_kind == "SWITCH":
            self.channel_spin.setRange(1, 16)
            self.command_combo.addItem("OFF", "OFF")
            self.command_combo.addItem("ON", "ON")
            self.command_combo.addItem("TIMED_ON", "TIMED_ON")
            self.command_combo.setCurrentIndex(1)
        else:
            self.channel_spin.setRange(1, 24)
            self.command_combo.addItem("STOP", "STOP")
            self.command_combo.addItem("OPEN", "OPEN")
            self.command_combo.addItem("CLOSE", "CLOSE")
            self.command_combo.addItem("TIMED_OPEN", "TIMED_OPEN")
            self.command_combo.addItem("TIMED_CLOSE", "TIMED_CLOSE")

        self.command_combo.blockSignals(False)
        self._on_command_changed()

    def _on_command_changed(self):
        command = self.command_combo.currentData()
        timed_commands = {
            "TIMED_ON",
            "TIMED_OPEN",
            "TIMED_CLOSE",
        }

        is_timed = command in timed_commands
        self.runtime_edit.setEnabled(is_timed)

        if not is_timed:
            self.runtime_edit.setText("0")

        self._update_preview()

    def _build_target(self) -> dict:
        actuator_kind = self.actuator_kind_combo.currentData()
        channel = self.channel_spin.value()

        if actuator_kind == "SWITCH":
            control_address = 503 + (channel - 1) * 4
            status_address = 203 + (channel - 1) * 4
        else:
            control_address = 567 + (channel - 1) * 4
            status_address = 267 + (channel - 1) * 4

        return {
            "slave_id": self.slave_id_spin.value(),
            "actuator_kind": actuator_kind,
            "channel": channel,
            "control_address": control_address,
            "status_address": status_address,
        }

    def _build_action(self) -> dict:
        target = self._build_target()
        actuator_kind = target["actuator_kind"]
        command = self.command_combo.currentData()

        runtime_text = self.runtime_edit.text().strip() or "0"
        try:
            runtime = int(runtime_text)
        except ValueError as exc:
            raise ValueError("Runtime must be an integer") from exc

        if runtime < 0 or runtime > 0xFFFFFFFF:
            raise ValueError(
                "Runtime must be between 0 and 4294967295"
            )

        timed_commands = {
            "TIMED_ON",
            "TIMED_OPEN",
            "TIMED_CLOSE",
        }

        if command in timed_commands:
            if runtime <= 0:
                raise ValueError(
                    f"{command} requires a runtime greater than 0"
                )
        else:
            runtime = 0

        if actuator_kind == "SWITCH":
            command_codes = {
                "OFF": 0,
                "ON": 201,
                "TIMED_ON": 202,
            }
        else:
            command_codes = {
                "STOP": 0,
                "OPEN": 301,
                "CLOSE": 302,
                "TIMED_OPEN": 303,
                "TIMED_CLOSE": 304,
            }

        command_code = command_codes[command]
        runtime_low = runtime & 0xFFFF
        runtime_high = (runtime >> 16) & 0xFFFF

        return {
            **target,
            "start_address": target["control_address"],
            "command": command,
            "runtime": runtime,
            "command_code": command_code,
            "runtime_low": runtime_low,
            "runtime_high": runtime_high,
        }

    def _update_preview(self):
        try:
            action = self._build_action()
            self.address_label.setText(
                f"Control: {action['control_address']}  "
                f"Status: {action['status_address']}"
            )
            self.values_label.setText(
                "FC16 values: "
                f"[{action['command_code']}, AUTO, "
                f"{action['runtime_low']}, {action['runtime_high']}]"
            )
        except ValueError as exc:
            self.address_label.setText("Control: -  Status: -")
            self.values_label.setText(f"Invalid input: {exc}")

    def _send_command(self):
        try:
            action = self._build_action()
        except ValueError as exc:
            QMessageBox.warning(
                self,
                "Invalid ACT-RS-V5 command",
                str(exc),
            )
            return

        self.result_label.setText("Result: sending command ...")
        self.command_requested.emit(action)

    def _read_status(self):
        target = self._build_target()
        self.result_label.setText("Result: reading channel status ...")
        self.status_requested.emit(target)

    def _detect_channels(self):
        request = {"slave_id": self.slave_id_spin.value()}
        self.result_label.setText("Result: detecting connected channels ...")
        self.detect_requested.emit(request)

    def show_worker_result(self, result: dict):
        control_mode = str(result.get("control_mode", "")).upper()

        if control_mode == "ACT_RS_V5_STATUS":
            if not result.get("success"):
                text = result.get("message", "Read status failed")
            else:
                text = (
                    f"Status: {result.get('state_name')} "
                    f"(code {result.get('state_code')}), "
                    f"OPID {result.get('opid')}, "
                    f"remaining {result.get('remaining_runtime')} s, "
                    f"registers {result.get('registers')}"
                )

        elif control_mode == "ACT_RS_V5_DETECT":
            if not result.get("success"):
                text = result.get("message", "Detection failed")
            else:
                switches = result.get("switch_channels", [])
                open_close = result.get("open_close_channels", [])
                text = (
                    f"Connected switches: {switches or 'none'}; "
                    f"open/close: {open_close or 'none'}"
                )

        elif control_mode == "ACT_RS_V5":
            text = (
                f"{result.get('message', 'Command finished')}; "
                f"OPID {result.get('opid')}; "
                f"address {result.get('address')}; "
                f"values {result.get('values')}"
            )
        else:
            text = result.get("message", "Finished")

        self.result_label.setText(f"Result: {text}")
