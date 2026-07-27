import time
import json
import threading
from PyQt5.QtCore import QObject, pyqtSignal, QTimer, pyqtSlot
import threading


class ModbusScanWorker(QObject):
    sensor_data_ready = pyqtSignal(dict)
    actuator_status_ready = pyqtSignal(dict, bool)  # states, changed
    action_result_ready = pyqtSignal(dict)
    relay_command_finished = pyqtSignal(dict)
    status_message = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, client, mqtt_device_sn_getter=None, parent=None):
        super().__init__(parent)

        self.client = client
        self.mqtt_device_sn_getter = mqtt_device_sn_getter

        self.running = False
        self.paused = False

        self.current_cfg = []
        self.actuator_cfg = []
        self.freq_seconds = 300
        self.actuator_freq = 10

        self.last_sensor_scan_time = 0
        self.last_actuator_scan_time = 0
        self.last_actuator_states = {}

        # ACT-RS-V5 requires a different OPID for every new command.
        # Key format: (slave_id, actuator_kind, channel)
        self.act_rs_v5_opids = {}

        self.config_lock = threading.Lock()
        self.modbus_lock = threading.Lock()

    @pyqtSlot()
    def start_loop(self):
        """在 worker thread 中启动扫描定时器"""
        self.running = True

        self.sensor_timer = QTimer(self)
        self.sensor_timer.timeout.connect(self._on_sensor_timer_timeout)

        self.actuator_timer = QTimer(self)
        self.actuator_timer.timeout.connect(self._on_actuator_timer_timeout)

        if self.current_cfg and self.freq_seconds > 0:
            self.sensor_timer.start(self.freq_seconds * 1000)

        if self.actuator_cfg and self.actuator_freq > 0:
            self.actuator_timer.start(self.actuator_freq * 1000)

    @pyqtSlot()
    def _on_sensor_timer_timeout(self):
        if not self.running or self.paused:
            return

        with self.config_lock:
            current_cfg = list(self.current_cfg)

        if not current_cfg:
            return

        self._scan_sensor_once(current_cfg)


    @pyqtSlot()
    def _on_actuator_timer_timeout(self):
        if not self.running or self.paused:
            return

        with self.config_lock:
            actuator_cfg = list(self.actuator_cfg)

        if not actuator_cfg:
            return

        self._scan_actuator_once(actuator_cfg)

    @pyqtSlot()
    def stop_loop(self):
        self.running = False

        if hasattr(self, "sensor_timer"):
            self.sensor_timer.stop()

        if hasattr(self, "actuator_timer"):
            self.actuator_timer.stop()

    @pyqtSlot(dict)
    def update_config(self, cfg_data: dict):
        """更新扫描配置，并重启 worker 内部 timer"""
        with self.config_lock:
            self.current_cfg = cfg_data.get("cfg", [])
            self.freq_seconds = cfg_data.get("freq", 300)
            self.actuator_cfg = cfg_data.get("actuator_cfg", [])
            self.actuator_freq = cfg_data.get("actuator_freq", 300)

            current_cfg = list(self.current_cfg)
            actuator_cfg = list(self.actuator_cfg)
            freq_seconds = self.freq_seconds
            actuator_freq = self.actuator_freq

        if hasattr(self, "sensor_timer"):
            self.sensor_timer.stop()
            if current_cfg and freq_seconds > 0:
                self.sensor_timer.start(freq_seconds * 1000)

        if hasattr(self, "actuator_timer"):
            self.actuator_timer.stop()
            if actuator_cfg and actuator_freq > 0:
                self.actuator_timer.start(actuator_freq * 1000)

    @pyqtSlot(dict)
    def enqueue_action(self, action_data: dict):
        """MQTT action：在 worker thread 中执行一次 Modbus action"""
        # breakpoint()
        self._execute_action(action_data)

    def _scan_sensor_once(self, cfg_list):
        if not self.client:
            self.status_message.emit("Warning: Modbus client not connected, skip sensor scan")
            return

        result_dict = {}

        for item in cfg_list:
            tag_code = item.get("tag_code")

            try:
                sensor_id = item.get("id")
                slave_id = item.get("slave_id", 1)
                reg_address = item.get("reg_address", 0)
                count = item.get("count", 1)
                data_type = item.get("data_type", "uint16")
                scale = item.get("scale", 1.0)

                read_timestamp = time.time_ns()
            
                with self.modbus_lock:
                    value = self.client.read_data_with_slave(
                        add=reg_address,
                        count=count,
                        converter=None,
                        little_endian=False,
                        slave_id=slave_id,
                    )

                time.sleep(0.05)

                converted = self._convert_modbus_value(value, data_type)
                final_value = converted * scale if isinstance(converted, (int, float)) else converted

                result_dict[tag_code] = {
                    "sensor_id": sensor_id,
                    "value": final_value,
                    "timestamp": read_timestamp,
                }

            except Exception as e:
                self.error_occurred.emit(f"Reading {tag_code} failed: {e}")
                result_dict[tag_code] = None

        self.sensor_data_ready.emit(result_dict)

    def _scan_actuator_once(self, actuator_cfg):
        if not self.client:
            return

        current_states = {}
        changed = False

        for item in actuator_cfg:
            try:
                device_id = item.get("id")
                actuator_type = str(
                    item.get("actuator_type", "RELAY_MODULE")
                ).upper()

                slave_id = item.get("slave_id", 1)
                reg_address = item.get("reg_address", 0)

                if not device_id:
                    self.error_occurred.emit("Actuator config missing device id")
                    continue

                # ---------- Relay module: FC01 read coils ----------
                if actuator_type == "RELAY_MODULE":
                    coil_count = item.get("coil_count", 8)

                    time.sleep(0.05)

                    with self.modbus_lock:
                        states = self.client.read_coils(
                            start_addr=reg_address,
                            count=coil_count,
                            slave_id=slave_id,
                        )

                    if states is None:
                        self.error_occurred.emit(
                            f"Read relay module failed: {device_id}"
                        )
                        continue

                    current_value = states

                # ---------- Analog module: FC03 read holding register ----------
                elif actuator_type == "ANALOG_MODULE":
                    time.sleep(0.05)

                    with self.modbus_lock:
                        raw_value = self.client.read_data_with_slave(
                            add=reg_address,
                           count=1,
                            slave_id=slave_id,
                            converter=None,
                            little_endian=False,
                        )

                    if isinstance(raw_value, list):
                        raw_value = raw_value[0] if raw_value else None

                    if raw_value is None:
                        self.error_occurred.emit(
                            f"Read analog module failed: {device_id}"
                        )
                        continue

                    # Current temporary rule: scale = 1
                    scale = item.get("scale", 1)
                    current_value = raw_value * scale

                else:
                    self.error_occurred.emit(
                       f"Unsupported actuator type: {actuator_type}"
                    )
                    continue

                current_states[device_id] = current_value

                last_value = self.last_actuator_states.get(device_id)
                if last_value != current_value:
                    changed = True

            except Exception as e:
                self.error_occurred.emit(
                    f"Read actuator failed: {e}"
                )

        self.last_actuator_states = current_states.copy()
        self.actuator_status_ready.emit(current_states, changed)

    def _next_act_rs_v5_opid(
        self,
        slave_id: int,
        actuator_kind: str,
        channel: int,
    ) -> int:
        """
        Generate the next ACT-RS-V5 OPID for one actuator channel.

        The device ignores a command when its OPID is the same as the
        previous command received by that channel.
        """
        key = (
            int(slave_id),
            str(actuator_kind).upper(),
            int(channel),
        )

        previous_opid = self.act_rs_v5_opids.get(key)

        if previous_opid is None:
            # Avoid always starting from the same value after application restart.
            next_opid = 0
        else:
            next_opid = (previous_opid + 1) & 0xFFFF

        self.act_rs_v5_opids[key] = next_opid
        return next_opid

    @staticmethod
    def _normalize_act_rs_v5_kind(actuator_kind: str) -> str:
        normalized = str(actuator_kind).strip().upper()
        if normalized == "SWITCH":
            return "SWITCH"
        if normalized in {
            "OPEN_CLOSE",
            "OPEN-CLOSE",
            "OPEN_CLOSE_ACTUATOR",
        }:
            return "OPEN_CLOSE"
        raise ValueError(
            f"Unsupported ACT-RS-V5 actuator kind: {actuator_kind}"
        )

    @classmethod
    def _act_rs_v5_status_address(
        cls,
        actuator_kind: str,
        channel: int,
    ) -> int:
        normalized_kind = cls._normalize_act_rs_v5_kind(actuator_kind)

        if normalized_kind == "SWITCH":
            if not 1 <= channel <= 16:
                raise ValueError(
                    f"ACT-RS-V5 switch channel must be 1-16, got {channel}"
                )
            return 203 + (channel - 1) * 4

        if not 1 <= channel <= 24:
            raise ValueError(
                f"ACT-RS-V5 open/close channel must be 1-24, got {channel}"
            )
        return 267 + (channel - 1) * 4

    def _read_act_rs_v5_status(
        self,
        slave_id: int,
        actuator_kind: str,
        channel: int,
    ):
        normalized_kind = self._normalize_act_rs_v5_kind(actuator_kind)
        status_address = self._act_rs_v5_status_address(
            normalized_kind,
            channel,
        )

        with self.modbus_lock:
            registers = self.client.read_data_with_slave(
                add=status_address,
                count=4,
                slave_id=slave_id,
                converter=None,
                little_endian=False,
            )

        if not isinstance(registers, list) or len(registers) < 4:
            return None

        opid = int(registers[0]) & 0xFFFF
        state_code = int(registers[1]) & 0xFFFF
        runtime_low = int(registers[2]) & 0xFFFF
        runtime_high = int(registers[3]) & 0xFFFF
        remaining_runtime = runtime_low | (runtime_high << 16)

        if normalized_kind == "SWITCH":
            state_name = {
                0: "READY / OFF",
                201: "ON",
            }.get(state_code, f"UNKNOWN ({state_code})")
        else:
            state_name = {
                0: "READY / STOPPED",
                301: "OPENING",
                302: "CLOSING",
            }.get(state_code, f"UNKNOWN ({state_code})")

        self.act_rs_v5_opids[(slave_id, normalized_kind, channel)] = opid

        return {
            "slave_id": slave_id,
            "actuator_kind": normalized_kind,
            "channel": channel,
            "status_address": status_address,
            "registers": [int(value) & 0xFFFF for value in registers[:4]],
            "opid": opid,
            "state_code": state_code,
            "state_name": state_name,
            "remaining_runtime": remaining_runtime,
        }

    def _execute_action(self, action_data):
        if not self.client or not self.client.connected:
            self.error_occurred.emit("Modbus client not connected, action skipped")
            return

        try:
            control_mode = str(action_data.get("control_mode", "BINARY")).strip().upper()
            device_id = action_data.get("device_id")

            if control_mode == "ACT_RS_V5_STATUS":
                slave_id = int(action_data.get("slave_id", 1))
                channel = int(action_data.get("channel", 1))
                actuator_kind = self._normalize_act_rs_v5_kind(
                    action_data.get("actuator_kind", "SWITCH")
                )

                status = self._read_act_rs_v5_status(
                    slave_id=slave_id,
                    actuator_kind=actuator_kind,
                    channel=channel,
                )

                if status is None:
                    result = {
                        "device_id": device_id,
                        "control_mode": control_mode,
                        "slave_id": slave_id,
                        "actuator_kind": actuator_kind,
                        "channel": channel,
                        "success": False,
                        "changed": False,
                        "message": "ACT-RS-V5 channel status read failed",
                    }
                else:
                    result = {
                        "device_id": device_id,
                        "control_mode": control_mode,
                        "success": True,
                        "changed": False,
                        "message": "ACT-RS-V5 channel status read succeeded",
                        **status,
                    }

                self.action_result_ready.emit(result)
                return

            if control_mode == "ACT_RS_V5_DETECT":
                slave_id = int(action_data.get("slave_id", 1))

                with self.modbus_lock:
                    registers = self.client.read_data_with_slave(
                        add=101,
                        count=40,
                        slave_id=slave_id,
                        converter=None,
                        little_endian=False,
                    )

                if not isinstance(registers, list) or len(registers) < 40:
                    result = {
                        "device_id": device_id,
                        "control_mode": control_mode,
                        "slave_id": slave_id,
                        "success": False,
                        "changed": False,
                        "message": "ACT-RS-V5 connected-channel detection failed",
                    }
                else:
                    safe_registers = [
                        int(value) & 0xFFFF
                        for value in registers[:40]
                    ]
                    switch_channels = [
                        index + 1
                        for index, value in enumerate(safe_registers[:16])
                        if value == 102
                    ]
                    open_close_channels = [
                        index + 1
                        for index, value in enumerate(safe_registers[16:])
                        if value == 112
                    ]

                    result = {
                        "device_id": device_id,
                        "control_mode": control_mode,
                        "slave_id": slave_id,
                        "success": True,
                        "changed": False,
                        "switch_channels": switch_channels,
                        "open_close_channels": open_close_channels,
                        "registers": safe_registers,
                        "message": "ACT-RS-V5 connected-channel detection succeeded",
                    }

                self.action_result_ready.emit(result)
                return

            if control_mode == "ACT_RS_V5":
                slave_id = int(action_data.get("slave_id", 1))
                channel = int(action_data.get("channel", 1))
                actuator_kind = self._normalize_act_rs_v5_kind(
                    action_data.get("actuator_kind", "SWITCH")
                )
                command_name = str(action_data.get("command", "OFF")).strip().upper()
                runtime = int(action_data.get("runtime", 0))

                if runtime < 0 or runtime > 0xFFFFFFFF:
                    raise ValueError(
                        f"Runtime must be between 0 and 4294967295, got {runtime}"
                    )

                if actuator_kind == "SWITCH":
                    if not 1 <= channel <= 16:
                        raise ValueError(
                            f"ACT-RS-V5 switch channel must be 1-16, got {channel}"
                        )

                    start_address = 503 + (channel - 1) * 4

                    command_codes = {
                        "OFF": 0,
                        "ON": 201,
                        "TIMED_ON": 202,
                    }

                    timed_commands = {"TIMED_ON"}

                elif actuator_kind in {
                    "OPEN_CLOSE",
                    "OPEN-CLOSE",
                    "OPEN_CLOSE_ACTUATOR",
                }:
                    if not 1 <= channel <= 24:
                        raise ValueError(
                            f"ACT-RS-V5 open/close channel must be 1-24, "
                            f"got {channel}"
                        )

                    start_address = 567 + (channel - 1) * 4

                    command_codes = {
                        "STOP": 0,
                        "OPEN": 301,
                        "CLOSE": 302,
                        "TIMED_OPEN": 303,
                        "TIMED_CLOSE": 304,
                    }

                    timed_commands = {
                        "TIMED_OPEN",
                        "TIMED_CLOSE",
                    }

                else:
                    raise ValueError(
                        f"Unsupported ACT-RS-V5 actuator kind: {actuator_kind}"
                    )

                if command_name not in command_codes:
                    raise ValueError(
                        f"Unsupported command {command_name} "
                        f"for actuator kind {actuator_kind}"
                    )

                if command_name not in timed_commands:
                    runtime = 0
                elif runtime <= 0:
                    raise ValueError(
                        f"{command_name} requires a runtime greater than 0"
                    )

                command_code = command_codes[command_name]

                opid_value = action_data.get("opid")
                opid_key = (slave_id, actuator_kind, channel)

                if opid_value is None:
                    if opid_key not in self.act_rs_v5_opids:
                        # Synchronize from the real channel before generating
                        # the next OPID. A failed read falls back to 0.
                        self._read_act_rs_v5_status(
                            slave_id=slave_id,
                            actuator_kind=actuator_kind,
                            channel=channel,
                        )

                    opid = self._next_act_rs_v5_opid(
                        slave_id=slave_id,
                        actuator_kind=actuator_kind,
                        channel=channel,
                    )
                else:
                    opid = int(opid_value) & 0xFFFF
                    self.act_rs_v5_opids[opid_key] = opid

                # ACT-RS-V5 stores a 32-bit runtime in two 16-bit registers:
                # lower word first, then upper word.
                runtime_low = runtime & 0xFFFF
                runtime_high = (runtime >> 16) & 0xFFFF

                register_values = [
                    command_code,
                    opid,
                    runtime_low,
                    runtime_high,
                ]

                with self.modbus_lock:
                    success = self.client.write_multiple_holding_registers(
                        address=start_address,
                        values=register_values,
                        slave_id=slave_id,
                    )

                result = {
                    "device_id": device_id,
                    "control_mode": control_mode,
                    "actuator_kind": actuator_kind,
                    "slave_id": slave_id,
                    "channel": channel,
                    "command": command_name,
                    "command_code": command_code,
                    "opid": opid,
                    "runtime": runtime,
                    "address": start_address,
                    "values": register_values,
                    "changed": success,
                    "message": (
                        "ACT-RS-V5 command executed"
                        if success
                        else "ACT-RS-V5 command sent but no valid response received"
                    ),
                }

                self.action_result_ready.emit(result)
                return

            if control_mode == "BINARY":
                slave_id = action_data.get("slave_id", 100)
                address = action_data.get("coil_ch", 0)
                val = action_data.get("val", False)
                coil_address = action_data.get("coil_address", 0)
                coil_count = action_data.get("coil_count", 8)

                last_status_vals = self.last_actuator_states.get(device_id)
                if last_status_vals and len(last_status_vals) > address:
                    if last_status_vals[address] == val:
                        self.action_result_ready.emit({
                            "device_id": device_id,
                            "states": last_status_vals,
                            "changed": False,
                            "control_mode": control_mode,
                            "message": "Action skipped because state is already equal",
                        })
                        return

                with self.modbus_lock:
                    self.client.write_single_coil_with_slaveid(
                        slave_id=slave_id,
                        address=address,
                        value=val,
                    )

                    states = self.client.read_coils(
                        start_addr=coil_address,
                        count=coil_count,
                        slave_id=slave_id,
                    )

                if states is not None:
                    self.last_actuator_states[device_id] = states

                self.action_result_ready.emit({
                    "device_id": device_id,
                    "states": states,
                    "changed": True,
                    "control_mode": control_mode,
                    "message": "Action executed",
                })
                return

            if control_mode == "ANALOG":
                # breakpoint()
                prerequisite = action_data.get("prerequisite")

                if prerequisite:
                    prerequisite_device_id = prerequisite.get("device_id")
                    device_states = self.last_actuator_states.get(prerequisite_device_id)
                    channel = prerequisite.get(
                        "coil_ch",
                        prerequisite.get("coil_address", prerequisite.get("reg_address", 0))
                    )
                    required_state = prerequisite.get("required_state")

                    if (
                        not isinstance(device_states, list)
                        or channel >= len(device_states)
                        or device_states[channel] != required_state
                    ):
                        self.action_result_ready.emit({
                            "device_id": device_id,
                            "value": action_data.get("val", 0),
                            "changed": False,
                            "control_mode": control_mode,
                            "message": "Action skipped because prerequisite is not satisfied",
                        })
                        return

                slave_id = action_data.get("slave_id", 100)
                address = action_data.get("reg_address")
                val = action_data.get("val", 0)

                with self.modbus_lock:
                    success = self.client.write_single_holding_register(
                        address=address,
                        value=val,
                        slave_id=slave_id,
                    )

                if not success:
                    self.action_result_ready.emit({
                        "device_id": device_id,
                        "value": val,
                        "changed": False,
                        "control_mode": control_mode,
                        "message": "Analog action failed",
                    })
                    return

                self.last_actuator_states[device_id] = val
                self.action_result_ready.emit({
                    "device_id": device_id,
                    "value": val,
                    "changed": True,
                    "control_mode": control_mode,
                    "message": "Analog action executed",
                })
                return

            self.error_occurred.emit(f"Unsupported control mode: {control_mode}")

        except Exception as e:
            self.error_occurred.emit(f"Action failed: {e}")

    def _convert_modbus_value(self, value, data_type: str):
        if not value:
            return None

        try:
            if data_type == "uint16":
                return int(value[0]) if isinstance(value, list) else int(value)

            if data_type == "int16":
                raw = int(value[0]) if isinstance(value, list) else int(value)
                return raw if raw < 32768 else raw - 65536

            if data_type == "uint32":
                if isinstance(value, list) and len(value) >= 2:
                    return (value[0] << 16) | value[1]
                return int(value)

            if data_type == "float":
                return float(value[0]) if isinstance(value, list) else float(value)

            return value

        except Exception:
            return value
        
    @pyqtSlot(dict)
    def execute_relay_command(self, command: dict):
        """GUI Relay Control: execute manual relay control in worker thread."""

        channel = int(command.get("channel", 0))
        checked = bool(command.get("checked", False))
        old_state = bool(command.get("old_state", False))

        device_id = command.get("device_id")
        slave_id = int(command.get("slave_id", self.client.slave_id))
        reg_address = int(command.get("reg_address", 0))

        address = reg_address + channel

        try:
            with self.modbus_lock:
                success = self.client.write_single_coil_with_slaveid(
                    slave_id=slave_id,
                    address=address,
                    value=checked,
                )

            self.relay_command_finished.emit({
                "device_id": device_id,
                "slave_id": slave_id,
                "reg_address": reg_address,
                "channel": channel,
                "address": address,
                "checked": checked,
                "old_state": old_state,
                "success": success,
            })

        except Exception as e:
            self.relay_command_finished.emit({
                "device_id": device_id,
                "slave_id": slave_id,
                "reg_address": reg_address,
                "channel": channel,
                "address": address,
                "checked": checked,
                "old_state": old_state,
                "success": False,
                "error": str(e),
            })
