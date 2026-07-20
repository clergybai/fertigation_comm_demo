from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
)


class AnalogActuatorWidget(QWidget):
    """Analog actuator slider with relay prerequisite display."""

    value_change_requested = pyqtSignal(str, int)

    def __init__(
        self,
        device_id: str,
        value,
        minimum: int,
        maximum: int,
        relay_slave_id,
        relay_channel,
        relay_state,
        required_state: bool,
        prerequisite_ok: bool,
        parent=None,
    ):
        super().__init__(parent)

        self.device_id = device_id
        self.value = value
        self.minimum = int(minimum)
        self.maximum = int(maximum)

        self.relay_slave_id = relay_slave_id
        self.relay_channel = relay_channel
        self.relay_state = relay_state
        self.required_state = bool(required_state)
        self.prerequisite_ok = bool(prerequisite_ok)

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 8)
        layout.setSpacing(4)

        header_layout = QHBoxLayout()

        name_label = QLabel(f"Analog {self.device_id[:8]}")
        name_label.setStyleSheet(
            "color: #aaaaaa; font-size: 14px; font-weight: bold;"
        )

        self.value_label = QLabel(self._format_value(self.value))
        self.value_label.setStyleSheet(
            "color: #00ccff; font-size: 16px; font-weight: bold;"
        )

        header_layout.addWidget(name_label)
        header_layout.addStretch(1)
        header_layout.addWidget(self.value_label)
        layout.addLayout(header_layout)

        if self.relay_state is None:
            relay_state_text = "UNKNOWN"
        else:
            relay_state_text = "ON" if self.relay_state else "OFF"

        required_state_text = "ON" if self.required_state else "OFF"

        prerequisite_label = QLabel(
            f"← Relay {self.relay_slave_id} / CH{self.relay_channel}: "
            f"{relay_state_text} "
            f"(requires {required_state_text})"
        )

        if self.prerequisite_ok:
            prerequisite_label.setStyleSheet(
                "color: #00cc66; font-size: 12px;"
            )
        else:
            prerequisite_label.setStyleSheet(
                "color: #888888; font-size: 12px;"
            )

        layout.addWidget(prerequisite_label)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(self.minimum, self.maximum)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(1)
        self.slider.setFocusPolicy(Qt.NoFocus)

        try:
            slider_value = int(round(float(self.value)))
        except (TypeError, ValueError):
            slider_value = self.minimum

        slider_value = max(
            self.minimum,
            min(self.maximum, slider_value),
        )
        self.slider.setValue(slider_value)

        # Relay ON + valid analog value: allow local control.
        self.slider.setEnabled(
            self.prerequisite_ok and self.value is not None
        )

        if self.slider.isEnabled():
            self.slider.setToolTip("Drag and release to set analog value")
        else:
            self.slider.setToolTip(
                "Analog control is unavailable until the prerequisite relay is active"
            )

        self.slider.valueChanged.connect(self._update_value_label)
        self.slider.sliderReleased.connect(self._submit_value)

        layout.addWidget(self.slider)

    def _format_value(self, value):
        if value is None:
            return "N/A"

        try:
            numeric_value = float(value)
            if numeric_value.is_integer():
                return str(int(numeric_value))
        except (TypeError, ValueError):
            pass

        return str(value)

    def _update_value_label(self, value: int):
        self.value_label.setText(str(value))

    def _submit_value(self):
        if not self.slider.isEnabled():
            return

        self.value_change_requested.emit(
            self.device_id,
            self.slider.value(),
        )