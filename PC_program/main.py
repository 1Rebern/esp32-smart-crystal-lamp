import sys
from collections import deque
from typing import Deque

from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from lamp_client import LampWorker, TelemetryLogger, discover_lamps

# Стилі
DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #161920;
    color: #E4E7EC;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}
QGroupBox {
    border: 1px solid #2A303C;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 14px;
    font-weight: bold;
    color: #93C5FD;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit {
    background-color: #1F242E;
    border: 1px solid #343C4A;
    border-radius: 5px;
    padding: 5px 8px;
    color: #F3F4F6;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus {
    border: 1px solid #3B82F6;
}
QCheckBox {
    spacing: 8px;
    outline: none;
    color: #E4E7EC;
}
QPushButton {
    background-color: #262C38;
    border: 1px solid #384152;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
    outline: none;
}
QPushButton:hover {
    background-color: #313949;
}
QPushButton:pressed {
    background-color: #1D222B;
}
QPushButton[active="true"] {
    background-color: #1D355E;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#SunriseBtn {
    background-color: #D97706;
    border: 1px solid #F59E0B;
    color: #FFFFFF;
}
QPushButton#SunriseBtn:hover {
    background-color: #B45309;
}
QPushButton#DangerBtn {
    background-color: #DC2626;
    border: 1px solid #EF4444;
    color: #FFFFFF;
}
QTabWidget::pane {
    border: 1px solid #2A303C;
    border-radius: 8px;
    background-color: #1A1E26;
}
QTabBar::tab {
    background-color: #1F242E;
    border: 1px solid #2A303C;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 16px;
    margin-right: 4px;
    color: #9CA3AF;
    outline: none;
}
QTabBar::tab:selected {
    background-color: #1A1E26;
    color: #FFFFFF;
    font-weight: bold;
    border-top: 2px solid #3B82F6;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2A303C;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #3B82F6;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
}
"""

# Побудовф графіків телеметрії у реальному часі
class LiveTelemetryChart(QWidget):

    def __init__(self, max_points: int = 120, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.max_points = max_points
        self.raw_lux_hist: Deque[float] = deque(maxlen=max_points)
        self.filt_lux_hist: Deque[float] = deque(maxlen=max_points)
        self.bri_hist: Deque[float] = deque(maxlen=max_points)

    def add_point(self, raw_lux: float, filt_lux: float, brightness_pct: float):
        self.raw_lux_hist.append(raw_lux)
        self.filt_lux_hist.append(filt_lux)
        self.bri_hist.append(brightness_pct)
        self.update()

    def clear_data(self):
        self.raw_lux_hist.clear()
        self.filt_lux_hist.clear()
        self.bri_hist.clear()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        margin_l, margin_r, margin_t, margin_b = 48, 20, 32, 26
        plot_w = max(10, w - margin_l - margin_r)
        plot_h = max(10, h - margin_t - margin_b)

        painter.fillRect(0, 0, w, h, QColor("#13161C"))
        painter.setPen(QPen(QColor("#2A303C"), 1))
        painter.drawRect(margin_l, margin_t, plot_w, plot_h)

        painter.setFont(QFont("Segoe UI", 8))
        for step in range(5):
            y = margin_t + int(plot_h * step / 4)
            painter.setPen(QPen(QColor("#222733"), 1, Qt.DashLine))
            painter.drawLine(margin_l, y, margin_l + plot_w, y)
            pct_label = f"{100 - step * 25}%"
            painter.setPen(QColor("#8B949E"))
            painter.drawText(6, y + 4, pct_label)

        painter.setFont(QFont("Segoe UI", 9, QFont.Bold))
        painter.setPen(QColor("#60A5FA"))
        painter.drawText(margin_l, 20, "- Сирі люкси (норм.)")
        painter.setPen(QColor("#34D399"))
        painter.drawText(margin_l + 150, 20, "- EMA-фільтр (лк)")
        painter.setPen(QColor("#FBBF24"))
        painter.drawText(margin_l + 295, 20, "- Яскравість LED (%)")

        if len(self.bri_hist) < 2:
            painter.setPen(QColor("#6B7280"))
            painter.drawText(margin_l + 20, margin_t + plot_h // 2, "Очікування даних телеметрії...")
            return

        max_lux = max(max(self.raw_lux_hist, default=100.0), max(self.filt_lux_hist, default=100.0), 100.0)

        def draw_series(values: Deque[float], max_val: float, color_hex: str, width: float):
            pen = QPen(QColor(color_hex), width)
            painter.setPen(pen)
            dx = plot_w / max(1, self.max_points - 1)
            prev_x, prev_y = None, None
            for idx, val in enumerate(values):
                x = margin_l + idx * dx
                norm = min(1.0, max(0.0, val / max_val))
                y = margin_t + plot_h - norm * plot_h
                if prev_x is not None:
                    painter.drawLine(int(prev_x), int(prev_y), int(x), int(y))
                prev_x, prev_y = x, y

        draw_series(self.raw_lux_hist, max_lux, "#60A5FA", 1.5)
        draw_series(self.filt_lux_hist, max_lux, "#34D399", 2.2)
        draw_series(self.bri_hist, 100.0, "#FBBF24", 2.2)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Smart Crystal Lamp - Програмно-апаратний комплекс керування")
        self.resize(940, 640)
        self.setStyleSheet(DARK_STYLESHEET)

        self.worker = LampWorker(self)
        self.worker.telemetry_received.connect(self.on_telemetry_received)
        self.worker.connection_changed.connect(self.on_connection_changed)
        self.worker.error_occurred.connect(self.on_network_error)

        self.logger = TelemetryLogger()
        self._first_sync_done = False

        self._decor_debounce = QTimer(self)
        self._decor_debounce.setSingleShot(True)
        self._decor_debounce.setInterval(120)
        self._decor_debounce.timeout.connect(self.send_decor_command)

        self._build_ui()

        for widget in self.findChildren(QPushButton) + self.findChildren(QCheckBox):
            widget.setFocusPolicy(Qt.NoFocus)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setSpacing(10)
        root_layout.setContentsMargins(14, 14, 14, 14)

        # ----------Верхня панелька підключення пристрою----------
        conn_frame = QFrame()
        conn_frame.setStyleSheet("background-color: #1C2029; border-radius: 8px; border: 1px solid #2A303C;")
        conn_layout = QHBoxLayout(conn_frame)
        conn_layout.setContentsMargins(12, 8, 12, 8)

        self.btn_discover = QPushButton("Пошук у мережі (UDP)")
        self.btn_discover.clicked.connect(self.on_discover_clicked)

        self.input_ip = QLineEdit()
        self.input_ip.setPlaceholderText("IP-адреса ESP32 (напр. 192.168.1.105)")
        self.input_ip.setFixedWidth(210)

        self.btn_connect = QPushButton("Підключити")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.clicked.connect(self.on_connect_clicked)

        self.lbl_conn_status = QLabel("Не підключено")
        self.lbl_conn_status.setStyleSheet("color: #9CA3AF; font-weight: bold; border: none;")

        conn_layout.addWidget(self.btn_discover)
        conn_layout.addWidget(QLabel("IP:"))
        conn_layout.addWidget(self.input_ip)
        conn_layout.addWidget(self.btn_connect)
        conn_layout.addStretch()
        conn_layout.addWidget(self.lbl_conn_status)
        root_layout.addWidget(conn_frame)

        # ----------Основна область----------
        body_layout = QHBoxLayout()
        root_layout.addLayout(body_layout, 1)

        # ----------Ліва колонка: Режими та телеметрія----------
        left_col = QVBoxLayout()
        body_layout.addLayout(left_col, 1)

        mode_group = QGroupBox("Режим роботи комплексу")
        mode_layout = QVBoxLayout(mode_group)

        self.btn_mode_adaptive = QPushButton("Адаптивний (Sensor Fusion)")
        self.btn_mode_manual = QPushButton("Ручний декоративний")
        self.btn_mode_off = QPushButton("Вимкнути підсвітку")

        self.btn_mode_adaptive.clicked.connect(lambda: self.send_mode("adaptive"))
        self.btn_mode_manual.clicked.connect(lambda: self.send_mode("manual"))
        self.btn_mode_off.clicked.connect(lambda: self.send_mode("off"))

        mode_layout.addWidget(self.btn_mode_adaptive)
        mode_layout.addWidget(self.btn_mode_manual)
        mode_layout.addWidget(self.btn_mode_off)
        left_col.addWidget(mode_group)

        telem_group = QGroupBox("Поточний стан та сенсори")
        telem_grid = QGridLayout(telem_group)
        telem_grid.setVerticalSpacing(8)

        self.lbl_state = QLabel("-")
        self.lbl_state.setStyleSheet("color: #34D399; font-weight: bold;")
        self.lbl_lux = QLabel("- лк")
        self.lbl_raw_lux = QLabel("- лк")
        self.lbl_bri = QLabel("- %")
        self.lbl_cct = QLabel("- К")
        self.lbl_cloud = QLabel("- %")
        self.lbl_time = QLabel("-")

        rows = [
            ("Стан автомата (FSM):", self.lbl_state),
            ("Освітленість (EMA):", self.lbl_lux),
            ("Сирий сигнал BH1750:", self.lbl_raw_lux),
            ("Вихідна яскравість:", self.lbl_bri),
            ("Колірна температура:", self.lbl_cct),
            ("Хмарність (Open-Meteo):", self.lbl_cloud),
            ("Час МК (NTP):", self.lbl_time),
        ]
        for r_idx, (title, val_lbl) in enumerate(rows):
            telem_grid.addWidget(QLabel(title), r_idx, 0)
            telem_grid.addWidget(val_lbl, r_idx, 1, Qt.AlignRight)

        left_col.addWidget(telem_group)
        left_col.addStretch()

        # ----------Права колонка: Налаштування----------
        self.tabs = QTabWidget()
        body_layout.addWidget(self.tabs, 2)

        # Налаштування 1: Декоративні режими
        tab_decor = QWidget()
        decor_layout = QVBoxLayout(tab_decor)
        decor_form = QFormLayout()
        decor_form.setSpacing(12)

        self.combo_effect = QComboBox()
        self.combo_effect.addItem("Двоколірний градієнт (Gradient)", "gradient")
        self.combo_effect.addItem("Суцільний колір (Solid)", "solid")
        self.combo_effect.addItem("Динамічна веселка (Rainbow)", "rainbow")
        self.combo_effect.addItem("Північне сяйво (Aurora)", "aurora")
        self.combo_effect.addItem("Імітація свічки (Candle)", "candle")
        self.combo_effect.currentIndexChanged.connect(self._decor_debounce.start)

        h1_row = QHBoxLayout()
        self.slider_h1 = QSlider(Qt.Horizontal)
        self.slider_h1.setRange(0, 255)
        self.slider_h1.setValue(190)
        self.preview_h1 = QLabel()
        self.preview_h1.setFixedSize(28, 22)
        self.slider_h1.valueChanged.connect(self._on_decor_slider_changed)
        h1_row.addWidget(self.slider_h1)
        h1_row.addWidget(self.preview_h1)

        h2_row = QHBoxLayout()
        self.slider_h2 = QSlider(Qt.Horizontal)
        self.slider_h2.setRange(0, 255)
        self.slider_h2.setValue(250)
        self.preview_h2 = QLabel()
        self.preview_h2.setFixedSize(28, 22)
        self.slider_h2.valueChanged.connect(self._on_decor_slider_changed)
        h2_row.addWidget(self.slider_h2)
        h2_row.addWidget(self.preview_h2)

        bri_row = QHBoxLayout()
        self.slider_bri = QSlider(Qt.Horizontal)
        self.slider_bri.setRange(5, 255)
        self.slider_bri.setValue(180)
        self.lbl_bri_val = QLabel("180")
        self.lbl_bri_val.setFixedWidth(32)
        self.slider_bri.valueChanged.connect(self._on_decor_slider_changed)
        bri_row.addWidget(self.slider_bri)
        bri_row.addWidget(self.lbl_bri_val)

        spd_row = QHBoxLayout()
        self.slider_spd = QSlider(Qt.Horizontal)
        self.slider_spd.setRange(1, 100)
        self.slider_spd.setValue(40)
        self.lbl_spd_val = QLabel("40")
        self.lbl_spd_val.setFixedWidth(32)
        self.slider_spd.valueChanged.connect(self._on_decor_slider_changed)
        spd_row.addWidget(self.slider_spd)
        spd_row.addWidget(self.lbl_spd_val)

        decor_form.addRow("Світловий ефект:", self.combo_effect)
        decor_form.addRow("Основний відтінок (Hue 1):", h1_row)
        decor_form.addRow("Додатковий відтінок (Hue 2):", h2_row)
        decor_form.addRow("Яскравість (0–255):", bri_row)
        decor_form.addRow("Швидкість анімації:", spd_row)

        decor_layout.addLayout(decor_form)
        decor_layout.addStretch()

        btn_apply_decor = QPushButton("Застосувати та зберегти в NVS")
        btn_apply_decor.setObjectName("PrimaryBtn")
        btn_apply_decor.clicked.connect(lambda: self.send_decor_command(save_to_nvs=True))
        decor_layout.addWidget(btn_apply_decor)

        self.tabs.addTab(tab_decor, "Декор та колір")
        self._update_color_previews()

        # Налаштування 2: Налаштування адаптивного режиму
        tab_sched = QWidget()
        sched_layout = QVBoxLayout(tab_sched)
        sched_form = QFormLayout()
        sched_form.setSpacing(11)

        self.time_wake = QTimeEdit(QTime(7, 0))
        self.time_wake.setDisplayFormat("HH:mm")

        self.spin_sunrise_dur = QSpinBox()
        self.spin_sunrise_dur.setRange(5, 60)
        self.spin_sunrise_dur.setValue(30)
        self.spin_sunrise_dur.setSuffix(" хв")

        self.time_sleep = QTimeEdit(QTime(23, 30))
        self.time_sleep.setDisplayFormat("HH:mm")

        self.chk_weather = QCheckBox("Враховувати хмарність (Open-Meteo) для корекції піку світанку")
        self.chk_weather.setChecked(True)

        self.chk_night_light = QCheckBox("Вмикати нічник уночі (1900 К, 5 % при темряві < 15 лк)")
        self.chk_night_light.setChecked(False)

        self.chk_sunrise_any = QCheckBox("Запускати ранковий світанок у будь-якому режимі (навіть вимкненому)")
        self.chk_sunrise_any.setChecked(True)

        coords_row = QHBoxLayout()
        self.spin_lat = QDoubleSpinBox()
        self.spin_lat.setRange(-90.0, 90.0)
        self.spin_lat.setDecimals(4)
        self.spin_lat.setValue(48.6833)
        self.spin_lon = QDoubleSpinBox()
        self.spin_lon.setRange(-180.0, 180.0)
        self.spin_lon.setDecimals(4)
        self.spin_lon.setValue(26.5833)
        coords_row.addWidget(QLabel("Широта:"))
        coords_row.addWidget(self.spin_lat)
        coords_row.addWidget(QLabel("Довгота:"))
        coords_row.addWidget(self.spin_lon)

        sched_form.addRow("Час ранкового пробудження:", self.time_wake)
        sched_form.addRow("Тривалість імітації світанку:", self.spin_sunrise_dur)
        sched_form.addRow("Час відходу до сну:", self.time_sleep)
        sched_form.addRow("Погодний контекст:", self.chk_weather)
        sched_form.addRow("Нічний режим:", self.chk_night_light)
        sched_form.addRow("Пріоритет будильника:", self.chk_sunrise_any)
        sched_form.addRow("Координати для прогнозу:", coords_row)

        sched_layout.addLayout(sched_form)
        sched_layout.addStretch()

        btns_sched = QHBoxLayout()
        btn_save_sched = QPushButton("Зберегти розклад у пам'ять ESP32")
        btn_save_sched.setObjectName("PrimaryBtn")
        btn_save_sched.clicked.connect(self.send_schedule_command)

        btn_demo_sunrise = QPushButton("Запустити демо-світанок (30 с)")
        btn_demo_sunrise.setObjectName("SunriseBtn")
        btn_demo_sunrise.clicked.connect(self.send_demo_sunrise)

        btns_sched.addWidget(btn_save_sched)
        btns_sched.addWidget(btn_demo_sunrise)
        sched_layout.addLayout(btns_sched)

        self.tabs.addTab(tab_sched, "Розклад та світанок")

        # Налаштування 3: Графіки
        tab_test = QWidget()
        test_layout = QVBoxLayout(tab_test)

        self.chart = LiveTelemetryChart(max_points=120)
        test_layout.addWidget(self.chart)

        log_controls = QHBoxLayout()
        self.btn_csv = QPushButton("Почати запис експерименту в CSV")
        self.btn_csv.setObjectName("PrimaryBtn")
        self.btn_csv.clicked.connect(self.toggle_csv_logging)

        btn_clear_chart = QPushButton("Очистити графік")
        btn_clear_chart.clicked.connect(self.chart.clear_data)

        log_controls.addWidget(self.btn_csv)
        log_controls.addWidget(btn_clear_chart)
        test_layout.addLayout(log_controls)

        self.lbl_csv_status = QLabel("Запис у файл не ведеться.")
        self.lbl_csv_status.setStyleSheet("color: #9CA3AF;")
        test_layout.addWidget(self.lbl_csv_status)

        self.tabs.addTab(tab_test, "Графіки та тестування")

    # ----------Обробка подій----------
    def _update_color_previews(self):
        c1 = QColor.fromHsv(int(self.slider_h1.value() * 359 / 255), 245, 255)
        c2 = QColor.fromHsv(int(self.slider_h2.value() * 359 / 255), 245, 255)
        self.preview_h1.setStyleSheet(f"background-color: {c1.name()}; border-radius: 4px; border: 1px solid #FFF;")
        self.preview_h2.setStyleSheet(f"background-color: {c2.name()}; border-radius: 4px; border: 1px solid #FFF;")

    def _on_decor_slider_changed(self):
        self.lbl_bri_val.setText(str(self.slider_bri.value()))
        self.lbl_spd_val.setText(str(self.slider_spd.value()))
        self._update_color_previews()
        self._decor_debounce.start()

    def on_discover_clicked(self):
        self.lbl_conn_status.setText("Пошук у локальній мережі...")
        self.lbl_conn_status.repaint()
        devices = discover_lamps(timeout=1.2)
        if devices:
            ip = devices[0].get("ip", "")
            self.input_ip.setText(ip)
            self.lbl_conn_status.setText(f"Знайдено пристрій: {ip}")
        else:
            self.lbl_conn_status.setText("Пристрій не знайдено (введіть IP вручну)")

    def on_connect_clicked(self):
        if self.worker.isRunning():
            self.worker.disconnect_lamp()
            self.worker.wait(1000)
            return

        ip = self.input_ip.text().strip()
        if not ip:
            QMessageBox.warning(self, "Увага", "Введіть IP-адресу світильника або натисніть «Пошук у мережі».")
            return

        self._first_sync_done = False
        self.lbl_conn_status.setText("Підключення...")
        self.worker.connect_to(ip)

    def on_connection_changed(self, connected: bool, msg: str):
        self.lbl_conn_status.setText(msg)
        if connected:
            self.btn_connect.setText("Відключити")
            self.btn_connect.setObjectName("DangerBtn")
            self.lbl_conn_status.setStyleSheet("color: #34D399; font-weight: bold; border: none;")
        else:
            self.btn_connect.setText("Підключити")
            self.btn_connect.setObjectName("PrimaryBtn")
            self.lbl_conn_status.setStyleSheet("color: #F87171; font-weight: bold; border: none;")
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)

    def on_network_error(self, err_msg: str):
        self.lbl_conn_status.setText(err_msg)

    def send_mode(self, mode_str: str):
        self.worker.enqueue_command({"cmd": "set_mode", "mode": mode_str})

    def send_decor_command(self, save_to_nvs: bool = False):
        self._decor_debounce.stop()
        sent = self.worker.enqueue_command({
            "cmd": "set_decor",
            "effect": self.combo_effect.currentData(),
            "h1": self.slider_h1.value(),
            "h2": self.slider_h2.value(),
            "brightness": self.slider_bri.value(),
            "speed": self.slider_spd.value(),
            "save": save_to_nvs,
        })
        if save_to_nvs:
            if sent and self.worker.is_connected:
                self.lbl_conn_status.setText("Ефект застосовано та збережено в NVS")
            else:
                self.lbl_conn_status.setText("Помилка: немає з'єднання зі світильником")
                self.lbl_conn_status.setStyleSheet("color: #F87171; font-weight: bold; border: none;")

    def send_schedule_command(self):
        t_wake = self.time_wake.time()
        t_sleep = self.time_sleep.time()
        self.worker.enqueue_command({
            "cmd": "set_schedule",
            "wake_h": t_wake.hour(),
            "wake_m": t_wake.minute(),
            "sunrise_dur": self.spin_sunrise_dur.value(),
            "sleep_h": t_sleep.hour(),
            "sleep_m": t_sleep.minute(),
            "weather_corr": self.chk_weather.isChecked(),
            "night_light": self.chk_night_light.isChecked(),
            "sunrise_any_mode": self.chk_sunrise_any.isChecked(),
        })
        self.worker.enqueue_command({
            "cmd": "set_location",
            "lat": self.spin_lat.value(),
            "lon": self.spin_lon.value(),
        })
        QMessageBox.information(self, "Збережено", "Налаштування розкладу та режимів записано в NVS мікроконтролера.")

    def send_demo_sunrise(self):
        self.worker.enqueue_command({"cmd": "test_sunrise"})

    def toggle_csv_logging(self):
        if not self.logger.active:
            fname = self.logger.start()
            self.btn_csv.setText("Зупинити запис CSV")
            self.btn_csv.setObjectName("DangerBtn")
            self.lbl_csv_status.setText(f"Йде запис телеметрії у файл: {fname}")
            self.lbl_csv_status.setStyleSheet("color: #34D399;")
        else:
            fname = self.logger.stop()
            self.btn_csv.setText("Почати запис експерименту в CSV")
            self.btn_csv.setObjectName("PrimaryBtn")
            self.lbl_csv_status.setText(f"Файл збережено: {fname}")
            self.lbl_csv_status.setStyleSheet("color: #60A5FA;")
        self.btn_csv.style().unpolish(self.btn_csv)
        self.btn_csv.style().polish(self.btn_csv)

    def on_telemetry_received(self, data: dict):
        state = data.get("state", "UNKNOWN")
        lux = data.get("lux", 0.0)
        raw_lux = data.get("raw_lux", 0.0)
        bri = data.get("brightness_pct", 0)
        cct = data.get("cct_kelvin", 0)
        cloud = data.get("cloudiness", 0)
        t_str = data.get("time", "00:00:00")
        dst = " (літній)" if data.get("dst_active") else " (зимовий)"

        self.lbl_state.setText(state)
        self.lbl_lux.setText(f"{lux:.1f} лк")
        self.lbl_raw_lux.setText(f"{raw_lux:.1f} лк")
        self.lbl_bri.setText(f"{bri} %")
        self.lbl_cct.setText(f"{cct} К" if cct > 0 else "RGB (декор)")
        self.lbl_cloud.setText(f"{cloud} %")
        self.lbl_time.setText(t_str + dst)

        # Підсвічування активної кнопки режиму
        current_mode = data.get("mode", "")
        mode_buttons = {
            "adaptive": self.btn_mode_adaptive,
            "manual": self.btn_mode_manual,
            "off": self.btn_mode_off,
        }
        for mode_key, btn in mode_buttons.items():
            is_active = (mode_key == current_mode)
            if btn.property("active") != is_active:
                btn.setProperty("active", is_active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        # Синхронізація елементів керування із пам'яттю МК при першому підключенні
        if not self._first_sync_done and "settings" in data:
            self._first_sync_done = True
            s = data["settings"]
            self._decor_debounce.stop()
            self.slider_h1.blockSignals(True)
            self.slider_h2.blockSignals(True)
            self.slider_bri.blockSignals(True)
            self.slider_spd.blockSignals(True)

            idx = self.combo_effect.findData(s.get("effect", "gradient"))
            if idx >= 0:
                self.combo_effect.setCurrentIndex(idx)
            self.slider_h1.setValue(s.get("h1", 190))
            self.slider_h2.setValue(s.get("h2", 250))
            self.slider_bri.setValue(s.get("brightness", 180))
            self.slider_spd.setValue(s.get("speed", 40))
            self.lbl_bri_val.setText(str(self.slider_bri.value()))
            self.lbl_spd_val.setText(str(self.slider_spd.value()))
            self._update_color_previews()

            self.slider_h1.blockSignals(False)
            self.slider_h2.blockSignals(False)
            self.slider_bri.blockSignals(False)
            self.slider_spd.blockSignals(False)

            self.time_wake.setTime(QTime(s.get("wake_h", 7), s.get("wake_m", 0)))
            self.spin_sunrise_dur.setValue(s.get("sunrise_dur", 30))
            self.time_sleep.setTime(QTime(s.get("sleep_h", 23), s.get("sleep_m", 30)))
            self.chk_weather.setChecked(s.get("weather_corr", True))
            self.chk_night_light.setChecked(s.get("night_light", False))
            self.chk_sunrise_any.setChecked(s.get("sunrise_any_mode", True))

        # Оновлення графіка та запис у CSV
        self.chart.add_point(raw_lux, lux, bri)
        self.logger.log_row(data)

    def closeEvent(self, event):
        self.logger.stop()
        if self.worker.isRunning():
            self.worker.disconnect_lamp()
            self.worker.wait(1000)
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())