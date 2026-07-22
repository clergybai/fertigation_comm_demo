from PyQt5.QtCore import pyqtSignal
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
    command_requested = pyqtSignal(dict)

    def __init__(
        self,
        default_slave_id: int = 1,
        parent=None,
    ):
        super().__init__(parent)

        self.slave_id_spin = QSpinBox()
        self.slave_id_spin.setRange(1, 247)
        self.slave_id_spin.setValue(default_slave_id)

        self.actuator_kind_combo = QComboBox()
        self.actuator_kind_combo.addItem("Switch", "SWITCH")
        self.actuator_kind_combo.addItem("Open / Close", "OPEN_CLOSE")

        self.channel_spin = QSpinBox()
        self.channel_spin.setRange(1, 16)
        self.channel_spin.setValue(3)

        self.command_combo = QComboBox()

        self.runtime_edit = QLineEdit("0")
        self.runtime_edit.setPlaceholderText("Runtime in seconds")
        self.runtime_edit.setMaxLength(10)

        self.address_label = QLabel()
        self.values_label = QLabel()

        self.send_button = QPushButton("Send FC16 Command")

        self._build_ui()
        self._connect_signals()
        self._update_command_options()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self.setStyleSheet("""
            ActRsV5ControlWidget {
                border: 1px solid #666666;
                border-radius: 6px;
                background-color: #202020;
            }

            QLabel {
                color: #f0f0f0;
                font-size: 13px;
                border: none;
            }

            QSpinBox,
            QComboBox,
            QLineEdit {
                color: #f0f0f0;
                background-color: #333333;
                border: 1px solid #666666;
                border-radius: 4px;
                padding: 4px;
                min-height: 24px;
            }

            QSpinBox:disabled,
            QComboBox:disabled,
            QLineEdit:disabled {
                color: #999999;
                background-color: #292929;
            }

            QComboBox QAbstractItemView {
                color: #f0f0f0;
                background-color: #333333;
                selection-color: #ffffff;
                selection-background-color: #0066cc;
            }

            QPushButton {
                color: #ffffff;
                background-color: #0066cc;
                border: 1px solid #3388dd;
                border-radius: 4px;
                min-height: 32px;
                font-weight: bold;
                padding: 4px 10px;
            }

            QPushButton:hover {
                background-color: #1478d4;
            }

            QPushButton:pressed {
                background-color: #0054a8;
            }
        """)

        layout.addLayout(
            self._make_row("Slave ID", self.slave_id_spin)
        )
        layout.addLayout(
            self._make_row("Actuator type", self.actuator_kind_combo)
        )
        layout.addLayout(
            self._make_row("Channel", self.channel_spin)
        )
        layout.addLayout(
            self._make_row("Command", self.command_combo)
        )
        layout.addLayout(
            self._make_row("Runtime (s)", self.runtime_edit)
        )

        layout.addWidget(self.address_label)
        layout.addWidget(self.values_label)
        layout.addWidget(self.send_button)

    def _make_row(self, label_text: str, widget):
        row = QHBoxLayout()

        label = QLabel(label_text)
        label.setMinimumWidth(110)

        row.addWidget(label)
        row.addWidget(widget, 1)

        return row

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

    def _build_action(self) -> dict:
        actuator_kind = self.actuator_kind_combo.currentData()
        channel = self.channel_spin.value()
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
            start_address = 503 + (channel - 1) * 4

            command_codes = {
                "OFF": 0,
                "ON": 201,
                "TIMED_ON": 202,
            }
        else:
            start_address = 567 + (channel - 1) * 4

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
            "slave_id": self.slave_id_spin.value(),
            "actuator_kind": actuator_kind,
            "channel": channel,
            "command": command,
            "runtime": runtime,
            "start_address": start_address,
            "command_code": command_code,
            "runtime_low": runtime_low,
            "runtime_high": runtime_high,
        }

    def _update_preview(self):
        try:
            action = self._build_action()

            self.address_label.setText(
                f"Start address: {action['start_address']}"
            )

            self.values_label.setText(
                "Register values: "
                f"[{action['command_code']}, AUTO, "
                f"{action['runtime_low']}, "
                f"{action['runtime_high']}]"
            )

        except ValueError as exc:
            self.address_label.setText("Start address: -")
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

        self.command_requested.emit(action)